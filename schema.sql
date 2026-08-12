PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS concept_progress (
    concept_id TEXT PRIMARY KEY,
    stage INTEGER NOT NULL DEFAULT 0,
    due_at TEXT,
    lapses INTEGER NOT NULL DEFAULT 0,
    correct_streak INTEGER NOT NULL DEFAULT 0,
    times_seen INTEGER NOT NULL DEFAULT 0,
    times_correct_first_try INTEGER NOT NULL DEFAULT 0,
    last_seen_at TEXT,
    last_variant_id TEXT,
    minimum_attempt_index INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL CHECK (mode IN ('study', 'exam')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    score INTEGER,
    total INTEGER,
    submitted INTEGER NOT NULL DEFAULT 0,
    target INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_sequence INTEGER NOT NULL UNIQUE,
    session_id INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('study', 'exam')),
    shown_at TEXT NOT NULL,
    answered_at TEXT NOT NULL,
    selected_choice_id TEXT NOT NULL,
    correct INTEGER NOT NULL CHECK (correct IN (0, 1)),
    displayed_choice_order TEXT NOT NULL,
    response_ms INTEGER,
    FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS exam_items (
    session_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    displayed_choice_order TEXT NOT NULL,
    selected_choice_id TEXT,
    PRIMARY KEY(session_id, position),
    FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE TABLE IF NOT EXISTS study_items (
    session_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    concept_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    displayed_choice_order TEXT NOT NULL,
    selected_choice_id TEXT,
    answered INTEGER NOT NULL DEFAULT 0,
    correct INTEGER,
    shown_at TEXT NOT NULL,
    answered_at TEXT,
    response_ms INTEGER,
    is_retry INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(session_id, position),
    FOREIGN KEY(session_id) REFERENCES sessions(id)
);

CREATE INDEX IF NOT EXISTS idx_progress_due ON concept_progress(due_at);
CREATE INDEX IF NOT EXISTS idx_attempts_session ON attempts(session_id);
