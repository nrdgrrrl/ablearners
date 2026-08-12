from datetime import datetime, timezone

from scheduler import ProgressState
from storage import connect, export_payload, import_payload, init_db, reset_progress, upsert_progress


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
    try:
        import_payload(db, payload)
    except Exception:
        pass
    assert db.execute("SELECT times_seen FROM concept_progress WHERE concept_id='licensing.class7.minimum-age'").fetchone()["times_seen"] == 2
    db.close()
