"""SQLite persistence and content helpers for the single learner app."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from scheduler import ProgressState, ensure_utc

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
    payload = {"schema_version": 1, "exported_at": iso(now_utc()), "tables": {}}
    for table in tables:
        rows = db.execute(f"SELECT * FROM {table}").fetchall()
        payload["tables"][table] = [dict(row) for row in rows]
    return payload


def validate_import(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.get("schema_version") != 1 or not isinstance(payload.get("tables"), dict):
        raise ValueError("unsupported progress export")
    required = {"settings", "concept_progress", "sessions", "attempts", "exam_items", "study_items"}
    if not required.issubset(payload["tables"]):
        raise ValueError("progress export is missing tables")
    tables = payload["tables"]
    if any(not isinstance(tables[name], list) for name in required):
        raise ValueError("progress export tables must be lists")
    known_questions = question_index()
    known_variants = variant_index()
    for row in tables["settings"]:
        if not isinstance(row, dict) or not isinstance(row.get("key"), str) or not isinstance(row.get("value"), str):
            raise ValueError("invalid setting row")
    for row in tables["concept_progress"]:
        if not isinstance(row, dict) or not isinstance(row.get("concept_id"), str) or row["concept_id"] not in known_questions:
            raise ValueError("invalid progress row")
    for row in tables["sessions"]:
        if not isinstance(row, dict) or row.get("mode") not in {"study", "exam"} or not row.get("started_at"):
            raise ValueError("invalid session mode")
    for table in ("attempts", "exam_items", "study_items"):
        for row in tables[table]:
            if not isinstance(row, dict) or row.get("concept_id") not in known_questions or (row.get("concept_id"), row.get("variant_id")) not in known_variants:
                raise ValueError(f"invalid {table} row")
    return payload


def import_payload(db: sqlite3.Connection, payload: object) -> None:
    payload = validate_import(payload)
    tables = payload["tables"]
    db.execute("BEGIN")
    try:
        for table in ("study_items", "exam_items", "attempts", "sessions", "concept_progress"):
            db.execute(f"DELETE FROM {table}")
        for row in tables["concept_progress"]:
            columns = ["concept_id", "stage", "due_at", "lapses", "correct_streak", "times_seen", "times_correct_first_try", "last_seen_at", "last_variant_id", "minimum_attempt_index"]
            db.execute(f"INSERT INTO concept_progress ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row.get(column) for column in columns])
        for row in tables["sessions"]:
            columns = ["id", "mode", "started_at", "ended_at", "score", "total", "submitted", "target"]
            db.execute(f"INSERT INTO sessions ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row.get(column) for column in columns])
        for row in tables["attempts"]:
            columns = ["id", "attempt_sequence", "session_id", "concept_id", "variant_id", "mode", "shown_at", "answered_at", "selected_choice_id", "correct", "displayed_choice_order", "response_ms"]
            db.execute(f"INSERT INTO attempts ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row.get(column) for column in columns])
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
    db.execute("BEGIN")
    try:
        for table in ("study_items", "exam_items", "attempts", "sessions", "concept_progress"):
            db.execute(f"DELETE FROM {table}")
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
