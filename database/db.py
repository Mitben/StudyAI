"""SQLite connection management and schema initialization.

Uses Python's built-in sqlite3 module with foreign keys enabled so
all relationships remain consistent and beginner developers can read
every SQL query directly.
"""

import sqlite3
from pathlib import Path
from typing import Optional

from config import DATABASE_PATH


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open a SQLite connection configured with dict-like rows and foreign keys."""
    target = Path(db_path) if db_path else DATABASE_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[Path] = None) -> None:
    """Create all required tables and indexes if they do not exist."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS student_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                academic_year TEXT NOT NULL,
                course TEXT NOT NULL,
                subjects_summary TEXT DEFAULT '',
                daily_study_hours REAL NOT NULL DEFAULT 4.0,
                preferred_start_time TEXT NOT NULL DEFAULT '09:00',
                preferred_end_time TEXT NOT NULL DEFAULT '21:00',
                preferred_timings_label TEXT DEFAULT 'Morning & Evening',
                target_grades TEXT DEFAULT '',
                difficulty_areas TEXT DEFAULT '',
                session_duration_minutes INTEGER NOT NULL DEFAULT 50,
                break_duration_minutes INTEGER NOT NULL DEFAULT 10,
                revision_intervals TEXT NOT NULL DEFAULT '1,3,7',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                code TEXT DEFAULT '',
                color TEXT NOT NULL DEFAULT '#6C5CE7',
                target_grade TEXT DEFAULT '',
                difficulty_level INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                chapter TEXT NOT NULL DEFAULT 'General',
                title TEXT NOT NULL,
                difficulty INTEGER NOT NULL DEFAULT 3,
                estimated_minutes INTEGER NOT NULL DEFAULT 60,
                is_completed INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                topic_id INTEGER NULL,
                description TEXT DEFAULT '',
                category TEXT NOT NULL CHECK(category IN ('assignment', 'examination', 'revision', 'general study')),
                deadline TEXT NOT NULL,
                estimated_minutes INTEGER NOT NULL CHECK(estimated_minutes > 0),
                difficulty INTEGER NOT NULL DEFAULT 3 CHECK(difficulty BETWEEN 1 AND 5),
                priority TEXT NOT NULL CHECK(priority IN ('low', 'medium', 'high', 'critical')),
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'in_progress', 'completed')),
                missed_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                completed_at TEXT NULL,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS revision_schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                revision_number INTEGER NOT NULL,
                interval_days INTEGER NOT NULL,
                scheduled_date TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'completed', 'skipped')),
                completed_at TEXT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NULL,
                revision_id INTEGER NULL,
                subject_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                session_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                planned_minutes INTEGER NOT NULL,
                actual_minutes INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled', 'completed', 'skipped', 'partial')),
                session_type TEXT NOT NULL DEFAULT 'study' CHECK(session_type IN ('study', 'revision', 'adaptive_reschedule')),
                priority_score REAL NOT NULL DEFAULT 0.0,
                priority_reason TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL,
                FOREIGN KEY (revision_id) REFERENCES revision_schedules(id) ON DELETE SET NULL,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS study_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NULL,
                subject_id INTEGER NOT NULL,
                topic_id INTEGER NULL,
                task_id INTEGER NULL,
                estimated_minutes INTEGER NOT NULL,
                actual_minutes INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('completed', 'skipped', 'partial')),
                recorded_date TEXT NOT NULL,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES study_sessions(id) ON DELETE SET NULL,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_topics_subject ON topics(subject_id);
            CREATE INDEX IF NOT EXISTS idx_tasks_subject ON tasks(subject_id);
            CREATE INDEX IF NOT EXISTS idx_tasks_deadline ON tasks(deadline);
            CREATE INDEX IF NOT EXISTS idx_sessions_date ON study_sessions(session_date);
            CREATE INDEX IF NOT EXISTS idx_history_subject ON study_history(subject_id);
            CREATE INDEX IF NOT EXISTS idx_revisions_date ON revision_schedules(scheduled_date);
            """
        )
        conn.commit()
    finally:
        conn.close()
