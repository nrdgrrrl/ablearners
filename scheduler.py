"""Small deterministic scheduler for short-horizon Class 7 retrieval practice."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

INTERVALS = (
    timedelta(minutes=30),
    timedelta(hours=4),
    timedelta(days=1),
    timedelta(days=3),
    timedelta(days=7),
)


@dataclass
class ProgressState:
    stage: int = 0
    due_at: datetime | None = None
    lapses: int = 0
    correct_streak: int = 0
    times_seen: int = 0
    times_correct_first_try: int = 0
    last_seen_at: datetime | None = None
    last_variant_id: str | None = None
    minimum_attempt_index: int = 0


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def compress_due(now: datetime, interval: timedelta, test_at: datetime | None) -> datetime:
    """Cap a crossing review to one bounded useful review before the test."""
    now = ensure_utc(now)
    normal_due = now + interval
    if not test_at or normal_due < ensure_utc(test_at):
        return normal_due
    remaining = ensure_utc(test_at) - now
    if remaining <= timedelta(minutes=5):
        return now
    review_buffer = min(max(remaining * 0.20, timedelta(minutes=30)), timedelta(hours=12))
    due = max(now + timedelta(minutes=5), ensure_utc(test_at) - review_buffer)
    return min(due, ensure_utc(test_at))


def record_answer(
    progress: ProgressState,
    correct: bool,
    now: datetime,
    global_attempt_count: int,
    first_try: bool = True,
    test_at: datetime | None = None,
) -> ProgressState:
    """Return the next concept state without reading a clock or database."""
    now = ensure_utc(now)
    progress.times_seen += 1
    progress.last_seen_at = now
    if correct:
        progress.stage = min(progress.stage + 1, len(INTERVALS))
        progress.due_at = compress_due(now, INTERVALS[progress.stage - 1], test_at)
        progress.correct_streak += 1
        if first_try:
            progress.times_correct_first_try += 1
    else:
        progress.stage = max(0, progress.stage - 2)
        progress.due_at = now + timedelta(minutes=5)
        progress.minimum_attempt_index = global_attempt_count + 5
        progress.correct_streak = 0
        progress.lapses += 1
    return progress


def is_eligible(progress: ProgressState, now: datetime, attempt_count: int) -> bool:
    if progress.due_at is None:
        return False
    return ensure_utc(progress.due_at) <= ensure_utc(now) and attempt_count >= progress.minimum_attempt_index
