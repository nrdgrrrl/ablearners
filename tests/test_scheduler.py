from datetime import datetime, timedelta, timezone

from scheduler import INTERVALS, ProgressState, compress_due, is_eligible, record_answer


NOW = datetime(2026, 8, 11, 12, tzinfo=timezone.utc)


def test_new_correct_is_due_in_thirty_minutes():
    state = record_answer(ProgressState(), True, NOW, 1)
    assert state.stage == 1
    assert state.due_at == NOW + timedelta(minutes=30)


def test_new_wrong_is_due_in_five_minutes_and_waits_for_attempts():
    state = record_answer(ProgressState(), False, NOW, 7)
    assert state.due_at == NOW + timedelta(minutes=5)
    assert state.minimum_attempt_index == 12
    assert not is_eligible(state, NOW + timedelta(hours=1), 11)
    assert is_eligible(state, NOW + timedelta(hours=1), 12)


def test_wrong_later_stage_moves_back_two_and_bounds():
    state = ProgressState(stage=4)
    record_answer(state, False, NOW, 10)
    assert state.stage == 2
    state = ProgressState(stage=1)
    record_answer(state, False, NOW, 10)
    assert state.stage == 0


def test_correct_stage_is_capped_at_final_interval():
    state = ProgressState(stage=len(INTERVALS))
    record_answer(state, True, NOW, 10)
    assert state.stage == len(INTERVALS)
    assert state.due_at == NOW + INTERVALS[-1]


def test_test_date_compression_never_schedules_after_test():
    test_at = NOW + timedelta(hours=2)
    due = compress_due(NOW, timedelta(days=7), test_at)
    assert NOW <= due <= test_at
    assert compress_due(NOW, timedelta(minutes=1), test_at) == NOW + timedelta(minutes=1)
