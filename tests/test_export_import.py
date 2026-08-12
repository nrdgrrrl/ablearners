from scheduler import ProgressState
from storage import connect, export_payload, import_payload, init_db, upsert_progress


def test_export_import_round_trip(tmp_path):
    source = tmp_path / "source.sqlite3"
    restored = tmp_path / "restored.sqlite3"
    init_db(source)
    init_db(restored)
    db = connect(source)
    upsert_progress(db, "traffic.signals.solid-red", ProgressState(stage=3, lapses=1, times_seen=6))
    payload = export_payload(db)
    db2 = connect(restored)
    import_payload(db2, payload)
    row = db2.execute("SELECT * FROM concept_progress WHERE concept_id=?", ("traffic.signals.solid-red",)).fetchone()
    assert row["stage"] == 3
    assert row["lapses"] == 1
    assert row["times_seen"] == 6
    db.close()
    db2.close()
