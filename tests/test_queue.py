from datetime import datetime, timedelta, timezone

from app import concept_priority
from storage import connect, init_db, iso, upsert_progress
from scheduler import ProgressState


def test_lapsed_overdue_concept_outranks_unseen(tmp_path):
    path = tmp_path / "queue.sqlite3"
    init_db(path)
    db = connect(path)
    now = datetime.now(timezone.utc)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(due_at=now - timedelta(minutes=1), lapses=2, times_seen=1))
    selected = concept_priority(db, now, set(), [], None)
    assert selected == "licensing.class7.minimum-age"
    db.close()
