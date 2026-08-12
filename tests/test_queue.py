import random
from datetime import datetime, timedelta, timezone

import app as app_module
from app import concept_priority, insert_study_item, next_study_item
from scheduler import ProgressState, is_eligible, record_answer
from storage import connect, init_db, iso, load_questions, upsert_progress


def test_lapsed_overdue_concept_outranks_unseen(tmp_path):
    path = tmp_path / "queue.sqlite3"
    init_db(path)
    db = connect(path)
    now = datetime.now(timezone.utc)
    upsert_progress(db, "licensing.class7.minimum-age", ProgressState(due_at=now - timedelta(minutes=1), lapses=2, times_seen=1))
    selected = concept_priority(db, now, set(), [], None)
    assert selected == "licensing.class7.minimum-age"
    db.close()


def test_missed_concept_can_retry_again_after_second_miss(tmp_path, monkeypatch):
    path = tmp_path / "queue.sqlite3"
    init_db(path)
    db = connect(path)
    try:
        first_miss = datetime(2026, 8, 11, 12, tzinfo=timezone.utc)
        first_retry = first_miss + timedelta(minutes=5)
        second_retry = first_retry + timedelta(minutes=5)
        current_time = [first_miss]
        monkeypatch.setattr(app_module, "now_utc", lambda: current_time[0])

        session_id = db.execute(
            "INSERT INTO sessions(mode, started_at, target) VALUES ('study', ?, 10)",
            (iso(first_miss),),
        ).lastrowid
        concept_id = load_questions()[0]["concept_id"]
        insert_study_item(db, session_id, 0, concept_id, False, random.Random(1))
        first_item = db.execute(
            "SELECT * FROM study_items WHERE session_id=? AND position=0",
            (session_id,),
        ).fetchone()
        db.execute(
            "UPDATE study_items SET answered=1, correct=0, selected_choice_id='wrong' WHERE session_id=? AND position=0",
            (session_id,),
        )

        def add_attempt(sequence, item, at):
            db.execute(
                "INSERT INTO attempts(attempt_sequence, session_id, concept_id, variant_id, mode, shown_at, answered_at, selected_choice_id, correct, displayed_choice_order, response_ms) VALUES (?, ?, ?, ?, 'study', ?, ?, 'wrong', 0, ?, NULL)",
                (sequence, session_id, item["concept_id"], item["variant_id"], iso(at), iso(at), item["displayed_choice_order"]),
            )

        add_attempt(1, first_item, first_miss)
        state = record_answer(ProgressState(last_variant_id=first_item["variant_id"]), False, first_miss, 1)
        upsert_progress(db, concept_id, state)

        due_at = first_miss + timedelta(minutes=5)
        assert not is_eligible(state, due_at, 5)
        assert not is_eligible(state, due_at - timedelta(seconds=1), 6)
        assert is_eligible(state, due_at, 6)
        for sequence in range(2, 7):
            add_attempt(sequence, first_item, first_miss)

        current_time[0] = first_retry
        assert next_study_item(db, session_id, random.Random(2))
        retry_item = db.execute(
            "SELECT * FROM study_items WHERE session_id=? AND position=1",
            (session_id,),
        ).fetchone()
        assert retry_item["concept_id"] == concept_id
        assert retry_item["is_retry"] == 1

        db.execute(
            "UPDATE study_items SET answered=1, correct=0, selected_choice_id='wrong' WHERE session_id=? AND position=1",
            (session_id,),
        )
        add_attempt(7, retry_item, first_retry)
        state = record_answer(state, False, first_retry, 7)
        upsert_progress(db, concept_id, state)

        due_at = second_retry
        assert not is_eligible(state, due_at, 11)
        assert not is_eligible(state, due_at - timedelta(seconds=1), 12)
        assert is_eligible(state, due_at, 12)
        for sequence in range(8, 13):
            add_attempt(sequence, retry_item, first_retry)

        current_time[0] = second_retry
        assert next_study_item(db, session_id, random.Random(3))
        second_retry_item = db.execute(
            "SELECT * FROM study_items WHERE session_id=? AND position=2",
            (session_id,),
        ).fetchone()
        assert second_retry_item["concept_id"] == concept_id
        assert second_retry_item["is_retry"] == 1
    finally:
        db.close()
