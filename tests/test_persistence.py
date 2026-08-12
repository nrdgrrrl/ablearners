import json
from datetime import datetime, timezone

import pytest

from scheduler import ProgressState
from storage import connect, export_payload, import_payload, init_db, reset_progress, upsert_progress, variant_index


TABLES = ("settings", "concept_progress", "sessions", "attempts", "exam_items", "study_items")


def table_snapshot(db):
    return {table: [dict(row) for row in db.execute(f"SELECT * FROM {table}").fetchall()] for table in TABLES}


def test_progress_survives_reopen(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(stage=2, times_seen=4, last_seen_at=datetime.now(timezone.utc)))
    db.close()
    db = connect(path)
    row = db.execute("SELECT * FROM concept_progress WHERE concept_id=?", ("licensing.class7.minimum-age",)).fetchone()
    assert row["stage"] == 2
    assert row["times_seen"] == 4
    db.close()


def test_export_reads_in_one_snapshot_transaction(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    statements = []
    db.set_trace_callback(statements.append)

    export_payload(db)

    selects = [index for index, statement in enumerate(statements) if statement.lstrip().upper().startswith("SELECT")]
    assert statements.index("BEGIN") < selects[0]
    assert statements.index("ROLLBACK") > selects[-1]
    assert not db.in_transaction
    db.close()


def test_reset_clears_learner_state_but_not_settings(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(times_seen=1))
    reset_progress(db)
    assert db.execute("SELECT COUNT(*) AS n FROM concept_progress").fetchone()["n"] == 0
    assert db.execute("SELECT value FROM settings WHERE key='session_length'").fetchone()["value"] == "20"
    db.close()


def test_malformed_import_rolls_back_without_corrupting_state(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(times_seen=2))
    payload = export_payload(db)
    payload["tables"]["concept_progress"] = [{"concept_id": "broken"}]
    before = table_snapshot(db)
    with pytest.raises(ValueError, match="missing required field"):
        import_payload(db, payload)
    assert table_snapshot(db) == before
    assert db.execute("SELECT times_seen FROM concept_progress WHERE concept_id='licensing.class7.minimum-age'").fetchone()["times_seen"] == 2
    db.close()


def test_malformed_session_row_is_rejected_before_any_write(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(times_seen=2))
    payload = export_payload(db)
    db.execute("INSERT INTO settings(key, value) VALUES ('destination_only', 'preserve me')")
    payload["tables"]["sessions"] = [{"id": 1, "mode": "study"}]
    before = table_snapshot(db)

    with pytest.raises(ValueError, match=r"invalid sessions row 0: missing required field"):
        import_payload(db, payload)

    assert table_snapshot(db) == before
    db.close()


def test_invalid_reference_and_choice_data_is_rejected_before_any_write(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(times_seen=2))
    payload = export_payload(db)
    _item, variant = variant_index()[("licensing.class7.minimum-age", "licensing.class7.minimum-age.v1")]
    choice_order = json.dumps([choice["id"] for choice in variant["choices"]])
    payload["tables"]["sessions"] = [{
        "id": 10,
        "mode": "study",
        "started_at": "2026-08-11T10:00:00+00:00",
        "ended_at": None,
        "score": None,
        "total": None,
        "submitted": 0,
        "target": 5,
    }]
    payload["tables"]["study_items"] = [{
        "session_id": 999,
        "position": 0,
        "concept_id": "licensing.class7.minimum-age",
        "variant_id": "licensing.class7.minimum-age.v1",
        "displayed_choice_order": choice_order,
        "selected_choice_id": "not-a-choice",
        "answered": 0,
        "correct": None,
        "shown_at": "2026-08-11T10:00:00+00:00",
        "answered_at": None,
        "response_ms": None,
        "is_retry": 0,
    }]
    before = table_snapshot(db)

    with pytest.raises(ValueError, match="session_id must reference an exported study session"):
        import_payload(db, payload)

    assert table_snapshot(db) == before
    payload["tables"]["study_items"][0]["session_id"] = 10
    before = table_snapshot(db)
    with pytest.raises(ValueError, match="selected_choice_id must identify a displayed choice"):
        import_payload(db, payload)
    assert table_snapshot(db) == before
    db.close()


def test_import_rejects_progress_stage_outside_scheduler_intervals(tmp_path):
    path = tmp_path / "progress.sqlite3"
    init_db(path)
    db = connect(path)
    payload = export_payload(db)
    payload["tables"]["concept_progress"] = [
        {
            "concept_id": "licensing.class7.minimum-age",
            "stage": 999,
            "due_at": None,
            "lapses": 0,
            "correct_streak": 0,
            "times_seen": 0,
            "times_correct_first_try": 0,
            "last_seen_at": None,
            "last_variant_id": None,
            "minimum_attempt_index": 0,
        }
    ]
    with pytest.raises(ValueError, match="stage must be at most"):
        import_payload(db, payload)
    assert db.execute("SELECT COUNT(*) AS n FROM concept_progress").fetchone()["n"] == 0
    db.close()


def test_import_replaces_settings_and_normalizes_sparse_attempt_ordinals(tmp_path):
    source = tmp_path / "source.sqlite3"
    restored = tmp_path / "restored.sqlite3"
    init_db(source)
    init_db(restored)
    db = connect(source)
    db.execute("INSERT INTO sessions(id, mode, started_at, target) VALUES (10, 'study', ?, 5)", ("2026-08-11T10:00:00+00:00",))
    db.execute(
        "INSERT INTO attempts(id, attempt_sequence, session_id, concept_id, variant_id, mode, shown_at, answered_at, selected_choice_id, correct, displayed_choice_order, response_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (20, 100, 10, "licensing.class7.minimum-age", "licensing.class7.minimum-age.v1", "study", "2026-08-11T10:00:00+00:00", "2026-08-11T10:00:01+00:00", "a", 0, json.dumps(["a", "b", "c", "d"]), 1000),
    )
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(times_seen=1, lapses=1, minimum_attempt_index=105))
    payload = export_payload(db)
    destination = connect(restored)
    destination.execute("INSERT INTO settings(key, value) VALUES ('destination_only', 'remove me')")

    import_payload(destination, payload)

    assert destination.execute("SELECT value FROM settings WHERE key='destination_only'").fetchone() is None
    assert destination.execute("SELECT attempt_sequence FROM attempts WHERE id=20").fetchone()["attempt_sequence"] == 1
    assert destination.execute("SELECT minimum_attempt_index FROM concept_progress WHERE concept_id='licensing.class7.minimum-age'").fetchone()["minimum_attempt_index"] == 6
    db.close()
    destination.close()


def test_import_accepts_nullable_timestamps_and_empty_exam_selection(tmp_path):
    source = tmp_path / "source.sqlite3"
    restored = tmp_path / "restored.sqlite3"
    init_db(source)
    init_db(restored)
    db = connect(source)
    db.execute("INSERT INTO sessions(id, mode, started_at, ended_at, total, submitted, target) VALUES (30, 'exam', ?, NULL, 30, 0, 30)", ("2026-08-11T10:00:00+00:00",))
    db.execute(
        "INSERT INTO exam_items(session_id, position, concept_id, variant_id, displayed_choice_order, selected_choice_id) VALUES (?, ?, ?, ?, ?, ?)",
        (30, 0, "licensing.class7.minimum-age", "licensing.class7.minimum-age.v1", json.dumps(["a", "b", "c", "d"]), ""),
    )
    payload = export_payload(db)
    restored_db = connect(restored)

    import_payload(restored_db, payload)

    row = restored_db.execute("SELECT ended_at FROM sessions WHERE id=30").fetchone()
    assert row["ended_at"] is None
    assert restored_db.execute("SELECT selected_choice_id FROM exam_items WHERE session_id=30").fetchone()["selected_choice_id"] == ""
    db.close()
    restored_db.close()


def test_submitted_exam_with_blank_answer_round_trips(tmp_path):
    source = tmp_path / "source.sqlite3"
    restored = tmp_path / "restored.sqlite3"
    init_db(source)
    init_db(restored)
    db = connect(source)
    started_at = "2026-08-11T10:00:00+00:00"
    ended_at = "2026-08-11T10:05:00+00:00"
    choice_order = json.dumps(["a", "b", "c", "d"])
    db.execute(
        "INSERT INTO sessions(id, mode, started_at, ended_at, score, total, submitted, target) VALUES (?, 'exam', ?, ?, 0, 30, 1, 30)",
        (30, started_at, ended_at),
    )
    db.execute(
        "INSERT INTO exam_items(session_id, position, concept_id, variant_id, displayed_choice_order, selected_choice_id) VALUES (?, 0, ?, ?, ?, '')",
        (30, "licensing.class7.minimum-age", "licensing.class7.minimum-age.v1", choice_order),
    )
    db.execute(
        "INSERT INTO attempts(id, attempt_sequence, session_id, concept_id, variant_id, mode, shown_at, answered_at, selected_choice_id, correct, displayed_choice_order, response_ms) VALUES (?, 1, ?, ?, ?, 'exam', ?, ?, '', 0, ?, 300000)",
        (40, 30, "licensing.class7.minimum-age", "licensing.class7.minimum-age.v1", started_at, ended_at, choice_order),
    )
    payload = export_payload(db)
    restored_db = connect(restored)

    import_payload(restored_db, payload)

    assert restored_db.execute("SELECT submitted, score FROM sessions WHERE id=30").fetchone()["submitted"] == 1
    assert restored_db.execute("SELECT selected_choice_id FROM attempts WHERE id=40").fetchone()["selected_choice_id"] == ""
    db.close()
    restored_db.close()
