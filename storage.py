"""SQLite persistence and content helpers for the single learner app."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from scheduler import INTERVALS, ProgressState, ensure_utc

ROOT = Path(__file__).resolve().parent
CONTENT_PATH = ROOT / "data" / "questions.json"
DEFAULT_DB = ROOT / "data" / "progress.sqlite3"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    return ensure_utc(value).isoformat() if value else None


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_questions() -> list[dict]:
    return json.loads(CONTENT_PATH.read_text(encoding="utf-8"))


def question_index() -> dict[str, dict]:
    return {item["concept_id"]: item for item in load_questions()}


def variant_index() -> dict[tuple[str, str], dict]:
    return {(item["concept_id"], variant["variant_id"]): (item, variant) for item in load_questions() for variant in item["variants"]}


def connect(path: str | Path = DEFAULT_DB) -> sqlite3.Connection:
    db = sqlite3.connect(str(path), isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db(path: str | Path = DEFAULT_DB) -> None:
    db = connect(path)
    schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
    db.executescript(schema)
    db.executemany(
        "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
        [("session_length", "20"), ("test_at", "")],
    )
    db.close()


def progress_from_row(row: sqlite3.Row | None) -> ProgressState:
    if row is None:
        return ProgressState()
    return ProgressState(
        stage=row["stage"],
        due_at=parse_iso(row["due_at"]),
        lapses=row["lapses"],
        correct_streak=row["correct_streak"],
        times_seen=row["times_seen"],
        times_correct_first_try=row["times_correct_first_try"],
        last_seen_at=parse_iso(row["last_seen_at"]),
        last_variant_id=row["last_variant_id"],
        minimum_attempt_index=row["minimum_attempt_index"],
    )


def upsert_progress(db: sqlite3.Connection, concept_id: str, state: ProgressState) -> None:
    db.execute(
        """INSERT INTO concept_progress
        (concept_id, stage, due_at, lapses, correct_streak, times_seen,
         times_correct_first_try, last_seen_at, last_variant_id, minimum_attempt_index)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(concept_id) DO UPDATE SET
          stage=excluded.stage, due_at=excluded.due_at, lapses=excluded.lapses,
          correct_streak=excluded.correct_streak, times_seen=excluded.times_seen,
          times_correct_first_try=excluded.times_correct_first_try,
          last_seen_at=excluded.last_seen_at, last_variant_id=excluded.last_variant_id,
          minimum_attempt_index=excluded.minimum_attempt_index""",
        (
            concept_id,
            state.stage,
            iso(state.due_at),
            state.lapses,
            state.correct_streak,
            state.times_seen,
            state.times_correct_first_try,
            iso(state.last_seen_at),
            state.last_variant_id,
            state.minimum_attempt_index,
        ),
    )


def settings(db: sqlite3.Connection) -> dict[str, str]:
    return {row["key"]: row["value"] for row in db.execute("SELECT key, value FROM settings")}


def export_payload(db: sqlite3.Connection) -> dict:
    tables = ["settings", "concept_progress", "sessions", "attempts", "exam_items", "study_items"]
    own_transaction = not db.in_transaction
    if own_transaction:
        db.execute("BEGIN")
    try:
        payload = {"schema_version": 1, "exported_at": iso(now_utc()), "tables": {}}
        for table in tables:
            rows = db.execute(f"SELECT * FROM {table}").fetchall()
            payload["tables"][table] = [dict(row) for row in rows]
        return payload
    finally:
        if own_transaction:
            db.execute("ROLLBACK")


_IMPORT_COLUMNS = {
    "settings": {"key", "value"},
    "concept_progress": {
        "concept_id",
        "stage",
        "due_at",
        "lapses",
        "correct_streak",
        "times_seen",
        "times_correct_first_try",
        "last_seen_at",
        "last_variant_id",
        "minimum_attempt_index",
    },
    "sessions": {"id", "mode", "started_at", "ended_at", "score", "total", "submitted", "target"},
    "attempts": {
        "id",
        "attempt_sequence",
        "session_id",
        "concept_id",
        "variant_id",
        "mode",
        "shown_at",
        "answered_at",
        "selected_choice_id",
        "correct",
        "displayed_choice_order",
        "response_ms",
    },
    "exam_items": {"session_id", "position", "concept_id", "variant_id", "displayed_choice_order", "selected_choice_id"},
    "study_items": {
        "session_id",
        "position",
        "concept_id",
        "variant_id",
        "displayed_choice_order",
        "selected_choice_id",
        "answered",
        "correct",
        "shown_at",
        "answered_at",
        "response_ms",
        "is_retry",
    },
}
_SQLITE_INTEGER_MAX = 2**63 - 1


def _import_error(table: str, index: int, message: str) -> ValueError:
    return ValueError(f"invalid {table} row {index}: {message}")


def _import_row(table: str, index: int, row: object) -> dict:
    if not isinstance(row, dict):
        raise _import_error(table, index, "expected an object")
    missing = _IMPORT_COLUMNS[table] - row.keys()
    if missing:
        fields = ", ".join(sorted(missing))
        raise _import_error(table, index, f"missing required field(s): {fields}")
    unexpected = row.keys() - _IMPORT_COLUMNS[table]
    if unexpected:
        fields = ", ".join(sorted(repr(field) for field in unexpected))
        raise _import_error(table, index, f"unexpected field(s): {fields}")
    return row


def _import_int(table: str, index: int, row: dict, field: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    value = row[field]
    if isinstance(value, bool) or not isinstance(value, int) or not -(_SQLITE_INTEGER_MAX + 1) <= value <= _SQLITE_INTEGER_MAX:
        raise _import_error(table, index, f"{field} must be an integer")
    if minimum is not None and value < minimum:
        raise _import_error(table, index, f"{field} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise _import_error(table, index, f"{field} must be at most {maximum}")
    return value


def _import_nullable_int(table: str, index: int, row: dict, field: str, *, minimum: int | None = None) -> int | None:
    if row[field] is None:
        return None
    return _import_int(table, index, row, field, minimum=minimum)


def _import_timestamp(table: str, index: int, row: dict, field: str, *, nullable: bool = False) -> datetime | None:
    value = row[field]
    if value is None and nullable:
        return None
    if not isinstance(value, str) or not value:
        required = " or null" if nullable else ""
        raise _import_error(table, index, f"{field} must be an ISO-8601 timestamp{required}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise _import_error(table, index, f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise _import_error(table, index, f"{field} must include a timezone")
    return parsed


def _import_content_reference(
    table: str,
    index: int,
    row: dict,
    known_questions: dict[str, dict],
    known_variants: dict[tuple[str, str], dict],
) -> set[str]:
    concept_id = row["concept_id"]
    if not isinstance(concept_id, str) or concept_id not in known_questions:
        raise _import_error(table, index, "concept_id does not identify known content")
    variant_id = row["variant_id"]
    if not isinstance(variant_id, str) or (concept_id, variant_id) not in known_variants:
        raise _import_error(table, index, "variant_id does not belong to concept_id")
    _item, variant = known_variants[(concept_id, variant_id)]
    choice_ids = {choice["id"] for choice in variant["choices"]}
    displayed_order = row["displayed_choice_order"]
    if not isinstance(displayed_order, str):
        raise _import_error(table, index, "displayed_choice_order must be a JSON string")
    try:
        choice_order_value = json.loads(displayed_order)
    except (TypeError, json.JSONDecodeError) as exc:
        raise _import_error(table, index, "displayed_choice_order must contain valid JSON") from exc
    if (
        not isinstance(choice_order_value, list)
        or any(not isinstance(choice_id, str) for choice_id in choice_order_value)
        or len(choice_order_value) != len(choice_ids)
        or set(choice_order_value) != choice_ids
    ):
        raise _import_error(table, index, "displayed_choice_order must list each variant choice ID exactly once")
    return choice_ids


def _import_selected_choice(table: str, index: int, row: dict, choice_ids: set[str], *, nullable: bool, allow_empty: bool = False) -> None:
    value = row["selected_choice_id"]
    if value is None and nullable:
        return
    if value == "" and allow_empty:
        return
    if not isinstance(value, str) or value not in choice_ids:
        suffix = " or null" if nullable else ""
        raise _import_error(table, index, f"selected_choice_id must identify a displayed choice{suffix}")


def validate_import(payload: object) -> dict:
    if not isinstance(payload, dict) or isinstance(payload.get("schema_version"), bool) or payload.get("schema_version") != 1 or not isinstance(payload.get("tables"), dict):
        raise ValueError("unsupported progress export")
    required = {"settings", "concept_progress", "sessions", "attempts", "exam_items", "study_items"}
    if set(payload["tables"]) != required:
        raise ValueError("progress export tables must contain exactly the supported tables")
    tables = payload["tables"]
    if any(not isinstance(tables[name], list) for name in required):
        raise ValueError("progress export tables must be lists")
    if not isinstance(payload.get("exported_at"), str):
        raise ValueError("progress export exported_at must be an ISO-8601 timestamp")
    try:
        exported_at = datetime.fromisoformat(payload["exported_at"].replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("progress export exported_at must be an ISO-8601 timestamp") from exc
    if exported_at.tzinfo is None or exported_at.utcoffset() is None:
        raise ValueError("progress export exported_at must include a timezone")

    known_questions = question_index()
    known_variants = variant_index()

    setting_keys: set[str] = set()
    required_settings = {"session_length", "test_at"}
    for index, raw_row in enumerate(tables["settings"]):
        row = _import_row("settings", index, raw_row)
        if not isinstance(row["key"], str) or not row["key"]:
            raise _import_error("settings", index, "key must be a non-empty string")
        if row["key"] not in required_settings:
            raise _import_error("settings", index, f"unknown setting key {row['key']!r}")
        if row["key"] in setting_keys:
            raise _import_error("settings", index, f"duplicate key {row['key']!r}")
        setting_keys.add(row["key"])
        if not isinstance(row["value"], str):
            raise _import_error("settings", index, "value must be a string")
        if row["key"] == "session_length":
            if not row["value"].isascii() or not row["value"].isdigit() or not 5 <= int(row["value"]) <= 50:
                raise _import_error("settings", index, "session_length must be a decimal integer from 5 through 50")
        elif row["key"] == "test_at" and row["value"]:
            _import_timestamp("settings", index, {"test_at": row["value"]}, "test_at")
    if setting_keys != required_settings:
        missing = ", ".join(sorted(required_settings - setting_keys))
        raise ValueError(f"progress export settings must contain: {missing}")

    progress_ids: set[str] = set()
    progress_rows: list[dict] = []
    for index, raw_row in enumerate(tables["concept_progress"]):
        row = _import_row("concept_progress", index, raw_row)
        progress_rows.append(row)
        concept_id = row["concept_id"]
        if not isinstance(concept_id, str) or concept_id not in known_questions:
            raise _import_error("concept_progress", index, "concept_id does not identify known content")
        if concept_id in progress_ids:
            raise _import_error("concept_progress", index, f"duplicate concept_id {concept_id!r}")
        progress_ids.add(concept_id)
        _import_int("concept_progress", index, row, "stage", minimum=0, maximum=len(INTERVALS))
        _import_timestamp("concept_progress", index, row, "due_at", nullable=True)
        for field in ("lapses", "correct_streak", "times_seen", "times_correct_first_try", "minimum_attempt_index"):
            _import_int("concept_progress", index, row, field, minimum=0)
        _import_timestamp("concept_progress", index, row, "last_seen_at", nullable=True)
        last_variant_id = row["last_variant_id"]
        if last_variant_id is not None and (not isinstance(last_variant_id, str) or (concept_id, last_variant_id) not in known_variants):
            raise _import_error("concept_progress", index, "last_variant_id does not belong to concept_id")
        if row["times_correct_first_try"] > row["times_seen"]:
            raise _import_error("concept_progress", index, "times_correct_first_try cannot exceed times_seen")
        if row["correct_streak"] > row["times_seen"]:
            raise _import_error("concept_progress", index, "correct_streak cannot exceed times_seen")
        if row["lapses"] > row["times_seen"]:
            raise _import_error("concept_progress", index, "lapses cannot exceed times_seen")

    sessions: dict[int, dict] = {}
    for index, raw_row in enumerate(tables["sessions"]):
        row = _import_row("sessions", index, raw_row)
        session_id = _import_int("sessions", index, row, "id", minimum=1)
        if session_id in sessions:
            raise _import_error("sessions", index, f"duplicate id {session_id}")
        mode = row["mode"]
        if not isinstance(mode, str) or mode not in {"study", "exam"}:
            raise _import_error("sessions", index, "mode must be 'study' or 'exam'")
        started_at = _import_timestamp("sessions", index, row, "started_at")
        ended_at = _import_timestamp("sessions", index, row, "ended_at", nullable=True)
        if ended_at is not None and ended_at < started_at:
            raise _import_error("sessions", index, "ended_at cannot be before started_at")
        score = _import_nullable_int("sessions", index, row, "score", minimum=0)
        total = _import_nullable_int("sessions", index, row, "total", minimum=0)
        submitted = _import_int("sessions", index, row, "submitted", minimum=0, maximum=1)
        target = _import_int("sessions", index, row, "target", minimum=0)
        if mode == "study" and not 5 <= target <= 50:
            raise _import_error("sessions", index, "study target must be from 5 through 50")
        if mode == "exam" and target != 30:
            raise _import_error("sessions", index, "exam target must be 30")
        if submitted:
            if mode != "exam" or ended_at is None or score is None or total is None:
                raise _import_error("sessions", index, "submitted exam sessions require ended_at, score, and total")
        elif score is not None:
            raise _import_error("sessions", index, "unsubmitted sessions cannot have a score")
        if score is not None and total is not None and score > total:
            raise _import_error("sessions", index, "score cannot exceed total")
        sessions[session_id] = row

    attempt_ids: set[int] = set()
    attempt_sequences: set[int] = set()
    for index, raw_row in enumerate(tables["attempts"]):
        row = _import_row("attempts", index, raw_row)
        attempt_id = _import_int("attempts", index, row, "id", minimum=1)
        if attempt_id in attempt_ids:
            raise _import_error("attempts", index, f"duplicate id {attempt_id}")
        attempt_ids.add(attempt_id)
        sequence = _import_int("attempts", index, row, "attempt_sequence", minimum=1)
        if sequence in attempt_sequences:
            raise _import_error("attempts", index, f"duplicate attempt_sequence {sequence}")
        attempt_sequences.add(sequence)
        session_id = _import_int("attempts", index, row, "session_id", minimum=1)
        session = sessions.get(session_id)
        if session is None:
            raise _import_error("attempts", index, "session_id does not reference an exported session")
        if not isinstance(row["mode"], str) or row["mode"] not in {"study", "exam"} or row["mode"] != session["mode"]:
            raise _import_error("attempts", index, "mode must match the referenced session")
        choice_ids = _import_content_reference("attempts", index, row, known_questions, known_variants)
        shown_at = _import_timestamp("attempts", index, row, "shown_at")
        answered_at = _import_timestamp("attempts", index, row, "answered_at")
        if answered_at < shown_at:
            raise _import_error("attempts", index, "answered_at cannot be before shown_at")
        _import_selected_choice("attempts", index, row, choice_ids, nullable=False, allow_empty=row["mode"] == "exam")
        _import_int("attempts", index, row, "correct", minimum=0, maximum=1)
        _import_nullable_int("attempts", index, row, "response_ms", minimum=0)

    for index, row in enumerate(progress_rows):
        minimum_attempt_index = row["minimum_attempt_index"]
        if minimum_attempt_index and (minimum_attempt_index < 6 or minimum_attempt_index - 5 not in attempt_sequences):
            raise _import_error("concept_progress", index, "minimum_attempt_index does not reference an exported attempt")

    exam_positions: set[tuple[int, int]] = set()
    for index, raw_row in enumerate(tables["exam_items"]):
        row = _import_row("exam_items", index, raw_row)
        session_id = _import_int("exam_items", index, row, "session_id", minimum=1)
        session = sessions.get(session_id)
        if session is None or session["mode"] != "exam":
            raise _import_error("exam_items", index, "session_id must reference an exported exam session")
        position = _import_int("exam_items", index, row, "position", minimum=0)
        key = (session_id, position)
        if key in exam_positions:
            raise _import_error("exam_items", index, "duplicate session_id and position")
        exam_positions.add(key)
        choice_ids = _import_content_reference("exam_items", index, row, known_questions, known_variants)
        _import_selected_choice("exam_items", index, row, choice_ids, nullable=True, allow_empty=True)

    study_positions: set[tuple[int, int]] = set()
    for index, raw_row in enumerate(tables["study_items"]):
        row = _import_row("study_items", index, raw_row)
        session_id = _import_int("study_items", index, row, "session_id", minimum=1)
        session = sessions.get(session_id)
        if session is None or session["mode"] != "study":
            raise _import_error("study_items", index, "session_id must reference an exported study session")
        position = _import_int("study_items", index, row, "position", minimum=0)
        key = (session_id, position)
        if key in study_positions:
            raise _import_error("study_items", index, "duplicate session_id and position")
        study_positions.add(key)
        choice_ids = _import_content_reference("study_items", index, row, known_questions, known_variants)
        answered = _import_int("study_items", index, row, "answered", minimum=0, maximum=1)
        correct = _import_nullable_int("study_items", index, row, "correct", minimum=0)
        if correct is not None and correct > 1:
            raise _import_error("study_items", index, "correct must be 0, 1, or null")
        shown_at = _import_timestamp("study_items", index, row, "shown_at")
        answered_at = _import_timestamp("study_items", index, row, "answered_at", nullable=True)
        response_ms = _import_nullable_int("study_items", index, row, "response_ms", minimum=0)
        _import_int("study_items", index, row, "is_retry", minimum=0, maximum=1)
        _import_selected_choice("study_items", index, row, choice_ids, nullable=True)
        if answered:
            if row["selected_choice_id"] is None or correct is None or answered_at is None or response_ms is None:
                raise _import_error("study_items", index, "answered items require choice, correct, answered_at, and response_ms")
        elif any(row[field] is not None for field in ("selected_choice_id", "correct", "answered_at", "response_ms")):
            raise _import_error("study_items", index, "unanswered items cannot contain answer data")
        if answered_at is not None and answered_at < shown_at:
            raise _import_error("study_items", index, "answered_at cannot be before shown_at")
    return payload


def import_payload(db: sqlite3.Connection, payload: object) -> None:
    payload = validate_import(payload)
    tables = payload["tables"]
    attempts = sorted(tables["attempts"], key=lambda row: row["attempt_sequence"])
    normalized_attempt_sequence = {row["attempt_sequence"]: index for index, row in enumerate(attempts, start=1)}
    normalized_progress = []
    for row in tables["concept_progress"]:
        normalized = dict(row)
        if normalized["minimum_attempt_index"]:
            # Scheduler thresholds are count-based; convert the source failure
            # ordinal before restoring so sparse exports cannot postpone review.
            failed_sequence = normalized["minimum_attempt_index"] - 5
            normalized["minimum_attempt_index"] = normalized_attempt_sequence[failed_sequence] + 5
        normalized_progress.append(normalized)
    db.execute("BEGIN IMMEDIATE")
    try:
        for table in ("settings", "study_items", "exam_items", "attempts", "sessions", "concept_progress"):
            db.execute(f"DELETE FROM {table}")
        for row in normalized_progress:
            columns = ["concept_id", "stage", "due_at", "lapses", "correct_streak", "times_seen", "times_correct_first_try", "last_seen_at", "last_variant_id", "minimum_attempt_index"]
            db.execute(f"INSERT INTO concept_progress ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row.get(column) for column in columns])
        for row in tables["sessions"]:
            columns = ["id", "mode", "started_at", "ended_at", "score", "total", "submitted", "target"]
            db.execute(f"INSERT INTO sessions ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row.get(column) for column in columns])
        for sequence, row in enumerate(attempts, start=1):
            columns = ["id", "attempt_sequence", "session_id", "concept_id", "variant_id", "mode", "shown_at", "answered_at", "selected_choice_id", "correct", "displayed_choice_order", "response_ms"]
            values = [row.get(column) for column in columns]
            values[columns.index("attempt_sequence")] = sequence
            db.execute(f"INSERT INTO attempts ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", values)
        for table, columns in (("exam_items", ["session_id", "position", "concept_id", "variant_id", "displayed_choice_order", "selected_choice_id"]), ("study_items", ["session_id", "position", "concept_id", "variant_id", "displayed_choice_order", "selected_choice_id", "answered", "correct", "shown_at", "answered_at", "response_ms", "is_retry"])):
            for row in tables[table]:
                db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row.get(column) for column in columns])
        for row in tables["settings"]:
            db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (row["key"], row["value"]))
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise


def reset_progress(db: sqlite3.Connection) -> None:
    db.execute("BEGIN IMMEDIATE")
    try:
        for table in ("study_items", "exam_items", "attempts", "sessions", "concept_progress"):
            db.execute(f"DELETE FROM {table}")
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
