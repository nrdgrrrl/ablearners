"""Alberta Class 7 short-term spaced-repetition web app."""

from __future__ import annotations

import json
import random
import secrets
import sqlite3
from contextlib import contextmanager
from collections import defaultdict
from datetime import datetime, timezone
from hmac import compare_digest
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge

from scheduler import ProgressState, is_eligible, record_answer
from storage import (
    DEFAULT_DB,
    connect,
    export_payload,
    init_db,
    iso,
    load_questions,
    now_utc,
    parse_iso,
    progress_from_row,
    question_index,
    reset_progress,
    settings,
    upsert_progress,
    validate_import,
    import_payload,
    variant_index,
)

ROOT = Path(__file__).resolve().parent
LOCAL_ZONE = ZoneInfo("America/Edmonton")
app = Flask(__name__)
app.secret_key = secrets.token_hex(16)
app.config["DATABASE"] = str(Path(__import__("os").environ.get("ABLEARNERS_DATABASE", DEFAULT_DB)))
app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def csrf_token() -> str:
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf() -> None:
    expected = session.get("_csrf_token")
    supplied = request.form.get("csrf_token", "")
    if not expected or not supplied or not compare_digest(supplied, expected):
        abort(400, description="Invalid or missing CSRF token.")


@app.before_request
def protect_state_changing_requests():
    if request.method == "POST":
        validate_csrf()


@app.context_processor
def inject_security():
    return {"csrf_token": csrf_token}


@contextmanager
def serialized_write(db_conn):
    db_conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if db_conn.in_transaction:
            db_conn.execute("ROLLBACK")
        raise
    else:
        db_conn.execute("COMMIT")


def required_form_session_id() -> int:
    session_id = request.form.get("session_id", type=int)
    if session_id is None or session_id <= 0:
        abort(400, description="A valid session_id is required.")
    return session_id


def db():
    init_db(app.config["DATABASE"])
    return connect(app.config["DATABASE"])


def local_display(value: str | None) -> str:
    parsed = parse_iso(value)
    return parsed.astimezone(LOCAL_ZONE).strftime("%b %-d, %Y at %-I:%M %p") if parsed else "Not set"


@app.template_filter("localtime")
def localtime_filter(value: str | None) -> str:
    return local_display(value)


@app.context_processor
def inject_globals():
    return {"current_year": datetime.now(LOCAL_ZONE).year, "local_zone": "America/Edmonton"}


def current_test_at(db_conn) -> datetime | None:
    return parse_iso(settings(db_conn).get("test_at"))


def choice_order(variant: dict, rng: random.Random) -> list[str]:
    ids = [choice["id"] for choice in variant["choices"]]
    rng.shuffle(ids)
    return ids


def session_row(db_conn, session_id: int | None, mode: str | None = None):
    if session_id is not None:
        row = db_conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    else:
        sql = "SELECT * FROM sessions WHERE ended_at IS NULL AND submitted=0"
        params: tuple = ()
        if mode:
            sql += " AND mode=?"
            params = (mode,)
        sql += " ORDER BY id DESC LIMIT 1"
        row = db_conn.execute(sql, params).fetchone()
    if row is None or (mode and row["mode"] != mode):
        abort(404)
    return row


def concept_priority(db_conn, now: datetime, excluded: set[str], recent_topics: list[str], previous_variant: str | None, allow_seen: bool = False) -> str | None:
    content = question_index()
    attempt_count = db_conn.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"]
    rows = {row["concept_id"]: row for row in db_conn.execute("SELECT * FROM concept_progress")}
    candidates = []
    for concept_id, item in content.items():
        if concept_id in excluded:
            continue
        progress = progress_from_row(rows.get(concept_id))
        unseen = progress.times_seen == 0
        due = is_eligible(progress, now, attempt_count)
        if not unseen and not due and not allow_seen:
            continue
        # Smaller tuple is higher priority: lapsed overdue, other due, unseen.
        tier = 0 if due and progress.lapses else 1 if due else 2
        topic_penalty = 1 if len(recent_topics) >= 2 and recent_topics[-1] == recent_topics[-2] == item["topic"] else 0
        adjacent_penalty = 1 if recent_topics and recent_topics[-1] == item["topic"] else 0
        variant_penalty = 1 if previous_variant and any(v["variant_id"] == previous_variant for v in item["variants"]) else 0
        candidates.append((tier, -progress.lapses, topic_penalty, adjacent_penalty, variant_penalty, concept_id))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][-1]


def choose_variant(item: dict, last_variant: str | None, rng: random.Random) -> dict:
    variants = list(item["variants"])
    alternatives = [variant for variant in variants if variant["variant_id"] != last_variant]
    if alternatives:
        variants = alternatives
    return rng.choice(variants)


def insert_study_item(db_conn, session_id: int, position: int, concept_id: str, is_retry: bool, rng: random.Random) -> None:
    item = question_index()[concept_id]
    last_variant = db_conn.execute("SELECT last_variant_id FROM concept_progress WHERE concept_id=?", (concept_id,)).fetchone()
    variant = choose_variant(item, last_variant["last_variant_id"] if last_variant else None, rng)
    db_conn.execute(
        "INSERT INTO study_items(session_id, position, concept_id, variant_id, displayed_choice_order, shown_at, is_retry) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (session_id, position, concept_id, variant["variant_id"], json.dumps(choice_order(variant, rng)), iso(now_utc()), int(is_retry)),
    )


def next_study_item(db_conn, session_id: int, rng: random.Random) -> bool:
    session = db_conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
    items = db_conn.execute("SELECT * FROM study_items WHERE session_id=? ORDER BY position", (session_id,)).fetchall()
    first_count = sum(1 for item in items if not item["is_retry"])
    answered_items = [item for item in items if item["answered"]]
    recent_topics = [question_index()[item["concept_id"]]["topic"] for item in answered_items[-3:]]
    previous_variant = items[-1]["variant_id"] if items else None
    presented = {item["concept_id"] for item in items}
    now = now_utc()
    # A missed concept already presented in this session may re-enter whenever eligible.
    attempt_count = db_conn.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"]
    eligible_retry = None
    progress_rows = {row["concept_id"]: row for row in db_conn.execute("SELECT * FROM concept_progress")}
    for concept_id in presented:
        row = progress_rows.get(concept_id)
        if row and row["lapses"] and is_eligible(progress_from_row(row), now, attempt_count):
            eligible_retry = concept_id
            break
    if eligible_retry:
        insert_study_item(db_conn, session_id, len(items), eligible_retry, True, rng)
        return True
    if first_count >= session["target"]:
        db_conn.execute("UPDATE sessions SET ended_at=? WHERE id=?", (iso(now), session_id))
        return False
    concept_id = concept_priority(db_conn, now, presented, recent_topics, previous_variant)
    if concept_id is None:
        db_conn.execute("UPDATE sessions SET ended_at=? WHERE id=?", (iso(now), session_id))
        return False
    insert_study_item(db_conn, session_id, len(items), concept_id, False, rng)
    return True


def response_time_ms(shown_at: str | None, now: datetime) -> int | None:
    displayed_at = parse_iso(shown_at)
    if displayed_at is None:
        return None
    return max(0, int((now - displayed_at).total_seconds() * 1000))


def apply_attempt(db_conn, session_id: int, mode: str, item: dict, variant: dict, selected_choice: str, displayed_order: list[str], shown_at: str, now: datetime, first_try: bool = True, response_started_at: str | None = None) -> bool:
    correct = selected_choice == variant["correct_choice_id"]
    next_sequence = db_conn.execute("SELECT COUNT(*) + 1 AS n FROM attempts").fetchone()["n"]
    progress_row = db_conn.execute("SELECT * FROM concept_progress WHERE concept_id=?", (item["concept_id"],)).fetchone()
    state = progress_from_row(progress_row)
    state.last_variant_id = variant["variant_id"]
    test_at = current_test_at(db_conn)
    record_answer(state, correct, now, next_sequence, first_try=first_try, test_at=test_at)
    upsert_progress(db_conn, item["concept_id"], state)
    response_ms = response_time_ms(response_started_at, now)
    db_conn.execute(
        "INSERT INTO attempts(attempt_sequence, session_id, concept_id, variant_id, mode, shown_at, answered_at, selected_choice_id, correct, displayed_choice_order, response_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (next_sequence, session_id, item["concept_id"], variant["variant_id"], mode, shown_at, iso(now), selected_choice, int(correct), json.dumps(displayed_order), response_ms),
    )
    return correct


def exam_selection(rng: random.Random) -> list[dict]:
    by_topic: dict[str, list[dict]] = defaultdict(list)
    for item in load_questions():
        by_topic[item["topic"]].append(item)
    for values in by_topic.values():
        rng.shuffle(values)
    topics = sorted(by_topic)
    selected: list[dict] = []
    while len(selected) < 30:
        progressed = False
        for topic in topics:
            if by_topic[topic] and len(selected) < 30:
                selected.append(by_topic[topic].pop())
                progressed = True
        if not progressed:
            raise ValueError("question bank has fewer than 30 concepts")
    rng.shuffle(selected)
    return selected


@app.get("/")
def dashboard():
    db_conn = db()
    try:
        all_questions = load_questions()
        now = now_utc()
        attempt_count = db_conn.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"]
        rows = {row["concept_id"]: row for row in db_conn.execute("SELECT * FROM concept_progress")}
        due = sum(1 for row in rows.values() if is_eligible(progress_from_row(row), now, attempt_count))
        unseen = sum(1 for item in all_questions if rows.get(item["concept_id"]) is None or rows[item["concept_id"]]["times_seen"] == 0)
        seen = sum(row["times_seen"] for row in rows.values())
        correct_first = sum(row["times_correct_first_try"] for row in rows.values())
        accuracy = round(correct_first / seen * 100) if seen else None
        topic_stats = defaultdict(lambda: {"seen": 0, "correct": 0, "lapses": 0})
        for item in all_questions:
            row = rows.get(item["concept_id"])
            if row:
                topic_stats[item["topic"]]["seen"] += row["times_seen"]
                topic_stats[item["topic"]]["correct"] += row["times_correct_first_try"]
                topic_stats[item["topic"]]["lapses"] += row["lapses"]
        weak_topics = sorted(((topic, data) for topic, data in topic_stats.items() if data["seen"]), key=lambda pair: (-(pair[1]["lapses"]), pair[1]["correct"] / pair[1]["seen"] if pair[1]["seen"] else 1))[:3]
        exams = db_conn.execute("SELECT * FROM sessions WHERE mode='exam' AND submitted=1 ORDER BY ended_at DESC LIMIT 5").fetchall()
        test_at = settings(db_conn).get("test_at") or ""
        test_countdown = None
        if test_at:
            remaining = parse_iso(test_at) - now
            if remaining.total_seconds() > 0:
                days = remaining.days
                hours = remaining.seconds // 3600
                test_countdown = f"{days}d {hours}h until your test"
            else:
                test_countdown = "Test date has passed"
        readiness = len(exams) >= 3 and all((exam["score"] or 0) >= 27 for exam in exams[:3]) and due < 10
        return render_template("dashboard.html", due=due, unseen=unseen, accuracy=accuracy, weak_topics=weak_topics, exams=exams, test_at=test_at, test_countdown=test_countdown, readiness=readiness, total_concepts=len(all_questions))
    finally:
        db_conn.close()


@app.post("/study/start")
def study_start():
    db_conn = db()
    try:
        with serialized_write(db_conn):
            if db_conn.execute("SELECT id FROM sessions WHERE mode='study' AND ended_at IS NULL LIMIT 1").fetchone():
                return redirect(url_for("study"))
            target = max(5, min(50, int(settings(db_conn).get("session_length", "20"))))
            now = now_utc()
            cursor = db_conn.execute("INSERT INTO sessions(mode, started_at, target) VALUES ('study', ?, ?)", (iso(now), target))
            session_id = cursor.lastrowid
            rng = random.Random(session_id * 7919)
            concept_id = concept_priority(db_conn, now, set(), [], None)
            if concept_id is None:
                flash("There are no study items available yet.", "error")
                return redirect(url_for("dashboard"))
            insert_study_item(db_conn, session_id, 0, concept_id, False, rng)
            return redirect(url_for("study", session_id=session_id))
    finally:
        db_conn.close()


@app.get("/study")
def study():
    db_conn = db()
    try:
        session_id = request.args.get("session_id", type=int)
        if session_id is None and db_conn.execute("SELECT id FROM sessions WHERE mode='study' AND ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone() is None:
            return render_template("study_start.html")
        session = session_row(db_conn, session_id, "study")
        item_row = db_conn.execute("SELECT * FROM study_items WHERE session_id=? ORDER BY position DESC LIMIT 1", (session["id"],)).fetchone()
        if item_row is None or (session["ended_at"] and item_row["answered"]):
            return render_template("study_complete.html", session=session, due_later=db_conn.execute("SELECT COUNT(*) AS n FROM concept_progress WHERE due_at IS NOT NULL").fetchone()["n"])
        item, variant = variant_index()[(item_row["concept_id"], item_row["variant_id"])]
        choices = {choice["id"]: choice for choice in variant["choices"]}
        ordered_choices = [choices[choice_id] for choice_id in json.loads(item_row["displayed_choice_order"])]
        answered_row = db_conn.execute("SELECT * FROM study_items WHERE session_id=? AND position=?", (session["id"], item_row["position"])).fetchone()
        return render_template("study.html", session=session, item=item, variant=variant, item_row=answered_row, choices=ordered_choices, db_position=item_row["position"], position=item_row["position"] + 1, answered=bool(answered_row["answered"]))
    finally:
        db_conn.close()


@app.post("/study/answer")
def study_answer():
    db_conn = db()
    try:
        session_id = required_form_session_id()
        position = request.form.get("position", type=int)
        selected = request.form.get("choice_id", "")
        with serialized_write(db_conn):
            session = session_row(db_conn, session_id, "study")
            row = db_conn.execute("SELECT * FROM study_items WHERE session_id=? AND position=?", (session["id"], position)).fetchone()
            if row is None:
                abort(404)
            if not row["answered"]:
                item, variant = variant_index()[(row["concept_id"], row["variant_id"])]
                valid_ids = {choice["id"] for choice in variant["choices"]}
                if selected not in valid_ids:
                    abort(400)
                now = now_utc()
                correct = apply_attempt(db_conn, session["id"], "study", item, variant, selected, json.loads(row["displayed_choice_order"]), row["shown_at"], now, response_started_at=row["shown_at"])
                db_conn.execute("UPDATE study_items SET selected_choice_id=?, answered=1, correct=?, answered_at=?, response_ms=? WHERE session_id=? AND position=?", (selected, int(correct), iso(now), response_time_ms(row["shown_at"], now), session["id"], position))
            return redirect(url_for("study", session_id=session["id"]))
    finally:
        db_conn.close()


@app.post("/study/next")
def study_next():
    db_conn = db()
    try:
        session_id = required_form_session_id()
        with serialized_write(db_conn):
            session = session_row(db_conn, session_id, "study")
            latest = db_conn.execute("SELECT * FROM study_items WHERE session_id=? ORDER BY position DESC LIMIT 1", (session["id"],)).fetchone()
            if latest is None or not latest["answered"]:
                return redirect(url_for("study", session_id=session["id"]))
            next_study_item(db_conn, session["id"], random.Random(session["id"] * 7919 + latest["position"] + 1))
            return redirect(url_for("study", session_id=session["id"]))
    finally:
        db_conn.close()


@app.get("/exam")
def exam():
    db_conn = db()
    try:
        session_id = request.args.get("session_id", type=int)
        if session_id is None and db_conn.execute("SELECT id FROM sessions WHERE mode='exam' AND submitted=0 AND ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone() is None:
            return render_template("exam_start.html")
        session = session_row(db_conn, session_id, "exam")
        if session["submitted"]:
            return redirect(url_for("exam_results", session_id=session["id"]))
        position = request.args.get("position", 0, type=int)
        items = db_conn.execute("SELECT * FROM exam_items WHERE session_id=? ORDER BY position", (session["id"],)).fetchall()
        if not items:
            abort(404)
        position = min(max(position, 0), len(items) - 1)
        current = items[position]
        item, variant = variant_index()[(current["concept_id"], current["variant_id"])]
        choices = {choice["id"]: choice for choice in variant["choices"]}
        ordered_choices = [choices[choice_id] for choice_id in json.loads(current["displayed_choice_order"])]
        safe_variant = {
            "prompt": variant["prompt"],
            "image": variant.get("image"),
            "image_alt": variant.get("image_alt"),
        }
        return render_template("exam.html", session=session, item=item, variant=safe_variant, choices=ordered_choices, items=items, current=current, position=position)
    finally:
        db_conn.close()


@app.post("/exam/start")
def exam_start():
    db_conn = db()
    try:
        with serialized_write(db_conn):
            active = db_conn.execute("SELECT id FROM sessions WHERE mode='exam' AND submitted=0 AND ended_at IS NULL LIMIT 1").fetchone()
            if active:
                return redirect(url_for("exam", session_id=active["id"]))
            rng = random.Random(secrets.randbits(64))
            selected = exam_selection(rng)
            session_id = db_conn.execute("INSERT INTO sessions(mode, started_at, total, target) VALUES ('exam', ?, 30, 30)", (iso(now_utc()),)).lastrowid
            for position, item in enumerate(selected):
                variant = choose_variant(item, None, rng)
                db_conn.execute("INSERT INTO exam_items(session_id, position, concept_id, variant_id, displayed_choice_order) VALUES (?, ?, ?, ?, ?)", (session_id, position, item["concept_id"], variant["variant_id"], json.dumps(choice_order(variant, rng))))
            return redirect(url_for("exam", session_id=session_id))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("dashboard"))
    finally:
        db_conn.close()


@app.post("/exam/answer")
def exam_answer():
    db_conn = db()
    try:
        session_id = required_form_session_id()
        position = request.form.get("position", type=int)
        selected = request.form.get("choice_id", "")
        with serialized_write(db_conn):
            session = session_row(db_conn, session_id, "exam")
            if session["submitted"]:
                return redirect(url_for("exam_results", session_id=session["id"]))
            row = db_conn.execute("SELECT * FROM exam_items WHERE session_id=? AND position=?", (session["id"], position)).fetchone()
            if row is None:
                abort(404)
            _, variant = variant_index()[(row["concept_id"], row["variant_id"])]
            if selected and selected not in {choice["id"] for choice in variant["choices"]}:
                abort(400)
            db_conn.execute("UPDATE exam_items SET selected_choice_id=? WHERE session_id=? AND position=?", (selected or None, session["id"], position))
            next_position = min(position + 1, 29)
            return redirect(url_for("exam", session_id=session["id"], position=next_position))
    finally:
        db_conn.close()


@app.post("/exam/submit")
def exam_submit():
    db_conn = db()
    try:
        session_id = required_form_session_id()
        with serialized_write(db_conn):
            session = session_row(db_conn, session_id, "exam")
            if session["submitted"]:
                return redirect(url_for("exam_results", session_id=session["id"]))
            now = now_utc()
            items = db_conn.execute("SELECT * FROM exam_items WHERE session_id=? ORDER BY position", (session["id"],)).fetchall()
            score = 0
            for row in items:
                item, variant = variant_index()[(row["concept_id"], row["variant_id"])]
                selected = row["selected_choice_id"] or ""
                # exam_items do not record when each question was displayed, so response_ms is unknown.
                correct = apply_attempt(db_conn, session["id"], "exam", item, variant, selected, json.loads(row["displayed_choice_order"]), session["started_at"], now)
                score += int(correct)
            db_conn.execute("UPDATE sessions SET submitted=1, ended_at=?, score=?, total=30 WHERE id=?", (iso(now), score, session["id"]))
            return redirect(url_for("exam_results", session_id=session["id"]))
    finally:
        db_conn.close()


@app.get("/exam/<int:session_id>/results")
def exam_results(session_id: int):
    db_conn = db()
    try:
        session = db_conn.execute("SELECT * FROM sessions WHERE id=? AND mode='exam'", (session_id,)).fetchone()
        if session is None or not session["submitted"]:
            abort(404)
        items = db_conn.execute("SELECT * FROM exam_items WHERE session_id=? ORDER BY position", (session_id,)).fetchall()
        content = question_index()
        variants = variant_index()
        missed = []
        breakdown = defaultdict(lambda: {"correct": 0, "total": 0})
        for row in items:
            item, variant = variants[(row["concept_id"], row["variant_id"])]
            correct = row["selected_choice_id"] == variant["correct_choice_id"]
            breakdown[item["topic"]]["total"] += 1
            breakdown[item["topic"]]["correct"] += int(correct)
            if not correct:
                missed.append({"item": item, "variant": variant, "selected": row["selected_choice_id"]})
        return render_template("exam_results.html", session=session, missed=missed, breakdown=sorted(breakdown.items()), passed=session["score"] >= 25)
    finally:
        db_conn.close()


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    db_conn = db()
    try:
        if request.method == "POST":
            try:
                session_length = max(5, min(50, int(request.form.get("session_length", "20"))))
                local_test = request.form.get("test_at", "").strip()
                test_value = ""
                if local_test:
                    test_value = iso(datetime.fromisoformat(local_test).replace(tzinfo=LOCAL_ZONE).astimezone(timezone.utc))
            except (TypeError, ValueError, OverflowError):
                flash("Settings rejected. Check the study length and test date.", "error")
                return redirect(url_for("settings_page"))
            db_conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('session_length',?)", (str(session_length),))
            db_conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('test_at',?)", (test_value,))
            flash("Settings saved.", "success")
            return redirect(url_for("settings_page"))
        values = settings(db_conn)
        local_test = ""
        if values.get("test_at"):
            local_test = parse_iso(values["test_at"]).astimezone(LOCAL_ZONE).strftime("%Y-%m-%dT%H:%M")
        return render_template("settings.html", values=values, local_test=local_test)
    finally:
        db_conn.close()


@app.get("/export")
def export_route():
    db_conn = db()
    try:
        response = jsonify(export_payload(db_conn))
        response.headers["Content-Disposition"] = "attachment; filename=ablearners-progress.json"
        return response
    finally:
        db_conn.close()


@app.post("/import")
def import_route():
    upload = request.files.get("progress_file")
    if upload is None:
        flash("Choose a progress export first.", "error")
        return redirect(url_for("settings_page"))
    try:
        payload = json.loads(upload.read().decode("utf-8"))
        validate_import(payload)
        db_conn = db()
        try:
            import_payload(db_conn, payload)
        finally:
            db_conn.close()
        flash("Progress restored.", "success")
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError, OverflowError, sqlite3.Error) as exc:
        flash(f"Import rejected: {exc}", "error")
    return redirect(url_for("settings_page"))


@app.post("/reset")
def reset_route():
    if request.form.get("confirmation") != "RESET":
        flash("Type RESET to confirm clearing learner progress.", "error")
        return redirect(url_for("settings_page"))
    db_conn = db()
    try:
        reset_progress(db_conn)
    finally:
        db_conn.close()
    flash("Learner progress cleared. Your content and settings remain.", "success")
    return redirect(url_for("settings_page"))


@app.errorhandler(RequestEntityTooLarge)
def request_entity_too_large(_error):
    flash("Import rejected. The uploaded file is too large.", "error")
    return render_template("error.html", code=413, message="That import is too large. Choose a smaller progress export."), 413


@app.get("/source/guide.pdf")
def source_guide():
    return send_file(ROOT / "sources" / "alberta-drivers-guide-2026.pdf", mimetype="application/pdf", as_attachment=False)


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", code=404, message="That study item is no longer available."), 404


if __name__ == "__main__":
    init_db(app.config["DATABASE"])
    app.run(host="0.0.0.0", port=8080, debug=False)
