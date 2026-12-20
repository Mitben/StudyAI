"""Data access layer (CRUD functions) for StudySync.

Each function executes clear parameterized SQL queries against SQLite
and returns plain Python dictionaries or lists of dictionaries.
"""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import SUBJECT_COLORS
from database.db import get_connection


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row_to_dict(row) -> Optional[Dict[str, Any]]:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Student Profile
# ---------------------------------------------------------------------------

def get_profile(db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """Return the active student profile, or None if not created yet."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM student_profiles ORDER BY id ASC LIMIT 1"
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def save_profile(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Create or update the student profile."""
    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT id FROM student_profiles ORDER BY id ASC LIMIT 1"
        ).fetchone()
        now = _now_iso()
        fields = (
            data["name"].strip(),
            data["academic_year"].strip(),
            data["course"].strip(),
            data.get("subjects_summary", "").strip(),
            float(data.get("daily_study_hours", 4.0)),
            data.get("preferred_start_time", "09:00").strip(),
            data.get("preferred_end_time", "21:00").strip(),
            data.get("preferred_timings_label", "Morning & Evening").strip(),
            data.get("target_grades", "").strip(),
            data.get("difficulty_areas", "").strip(),
            int(data.get("session_duration_minutes", 50)),
            int(data.get("break_duration_minutes", 10)),
            data.get("revision_intervals", "1,3,7").strip(),
            now,
        )
        if existing:
            conn.execute(
                """
                UPDATE student_profiles SET
                    name = ?, academic_year = ?, course = ?, subjects_summary = ?,
                    daily_study_hours = ?, preferred_start_time = ?, preferred_end_time = ?,
                    preferred_timings_label = ?, target_grades = ?, difficulty_areas = ?,
                    session_duration_minutes = ?, break_duration_minutes = ?,
                    revision_intervals = ?, updated_at = ?
                WHERE id = ?
                """,
                fields + (existing["id"],),
            )
            profile_id = existing["id"]
        else:
            cursor = conn.execute(
                """
                INSERT INTO student_profiles (
                    name, academic_year, course, subjects_summary,
                    daily_study_hours, preferred_start_time, preferred_end_time,
                    preferred_timings_label, target_grades, difficulty_areas,
                    session_duration_minutes, break_duration_minutes,
                    revision_intervals, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                fields,
            )
            profile_id = cursor.lastrowid
        conn.commit()
        row = conn.execute(
            "SELECT * FROM student_profiles WHERE id = ?", (profile_id,)
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def sync_profile_subjects_summary(db_path: Optional[Path] = None) -> None:
    """Keep the quick subject summary on the profile aligned with subjects table."""
    conn = get_connection(db_path)
    try:
        names = [
            r["name"]
            for r in conn.execute("SELECT name FROM subjects ORDER BY name ASC").fetchall()
        ]
        conn.execute(
            "UPDATE student_profiles SET subjects_summary = ?, updated_at = ?",
            (", ".join(names), _now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Subjects & Topics
# ---------------------------------------------------------------------------

def list_subjects(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Return all subjects enriched with topic and task counts."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT s.*,
                (SELECT COUNT(*) FROM topics t WHERE t.subject_id = s.id) AS total_topics,
                (SELECT COUNT(*) FROM topics t WHERE t.subject_id = s.id AND t.is_completed = 1) AS completed_topics,
                (SELECT COUNT(*) FROM tasks k WHERE k.subject_id = s.id AND k.status != 'completed') AS pending_tasks
            FROM subjects s
            ORDER BY s.name ASC
            """
        ).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            total = item["total_topics"]
            item["completion_pct"] = (
                round((item["completed_topics"] / total) * 100, 1) if total > 0 else 0.0
            )
            result.append(item)
        return result
    finally:
        conn.close()


def get_subject(subject_id: int, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def create_subject(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) AS c FROM subjects").fetchone()["c"]
        color = data.get("color") or SUBJECT_COLORS[count % len(SUBJECT_COLORS)]
        cursor = conn.execute(
            """
            INSERT INTO subjects (name, code, color, target_grade, difficulty_level, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"].strip(),
                data.get("code", "").strip(),
                color,
                data.get("target_grade", "").strip(),
                int(data.get("difficulty_level", 3)),
                _now_iso(),
            ),
        )
        conn.commit()
        subject_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        result = _row_to_dict(row)
    finally:
        conn.close()
    sync_profile_subjects_summary(db_path)
    return result


def update_subject(subject_id: int, data: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        if not existing:
            return None
        conn.execute(
            """
            UPDATE subjects SET name = ?, code = ?, color = ?, target_grade = ?, difficulty_level = ?
            WHERE id = ?
            """,
            (
                data.get("name", existing["name"]).strip(),
                data.get("code", existing["code"]).strip(),
                data.get("color", existing["color"]).strip(),
                data.get("target_grade", existing["target_grade"]).strip(),
                int(data.get("difficulty_level", existing["difficulty_level"])),
                subject_id,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM subjects WHERE id = ?", (subject_id,)).fetchone()
        result = _row_to_dict(row)
    finally:
        conn.close()
    sync_profile_subjects_summary(db_path)
    return result


def delete_subject(subject_id: int, db_path: Optional[Path] = None) -> bool:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
        conn.commit()
        deleted = cur.rowcount > 0
    finally:
        conn.close()
    if deleted:
        sync_profile_subjects_summary(db_path)
    return deleted


def list_topics(subject_id: Optional[int] = None, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        if subject_id is not None:
            rows = conn.execute(
                """
                SELECT t.*, s.name AS subject_name, s.color AS subject_color
                FROM topics t
                JOIN subjects s ON s.id = t.subject_id
                WHERE t.subject_id = ?
                ORDER BY t.chapter ASC, t.id ASC
                """,
                (subject_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT t.*, s.name AS subject_name, s.color AS subject_color
                FROM topics t
                JOIN subjects s ON s.id = t.subject_id
                ORDER BY s.name ASC, t.chapter ASC, t.id ASC
                """
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_topic(topic_id: int, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT t.*, s.name AS subject_name, s.color AS subject_color
            FROM topics t
            JOIN subjects s ON s.id = t.subject_id
            WHERE t.id = ?
            """,
            (topic_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def create_topic(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO topics (subject_id, chapter, title, difficulty, estimated_minutes, is_completed, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (
                int(data["subject_id"]),
                data.get("chapter", "General").strip() or "General",
                data["title"].strip(),
                int(data.get("difficulty", 3)),
                int(data.get("estimated_minutes", 60)),
                _now_iso(),
            ),
        )
        conn.commit()
        topic_id = cursor.lastrowid
    finally:
        conn.close()
    return get_topic(topic_id, db_path)


def update_topic(topic_id: int, data: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
        if not existing:
            return None
        is_completed = int(data.get("is_completed", existing["is_completed"]))
        completed_at = existing["completed_at"]
        if is_completed == 1 and not existing["is_completed"]:
            completed_at = _now_iso()
        elif is_completed == 0:
            completed_at = None

        conn.execute(
            """
            UPDATE topics SET
                chapter = ?, title = ?, difficulty = ?, estimated_minutes = ?,
                is_completed = ?, completed_at = ?
            WHERE id = ?
            """,
            (
                data.get("chapter", existing["chapter"]).strip() or "General",
                data.get("title", existing["title"]).strip(),
                int(data.get("difficulty", existing["difficulty"])),
                int(data.get("estimated_minutes", existing["estimated_minutes"])),
                is_completed,
                completed_at,
                topic_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_topic(topic_id, db_path)


def delete_topic(topic_id: int, db_path: Optional[Path] = None) -> bool:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

def list_tasks(
    status: Optional[str] = None,
    subject_id: Optional[int] = None,
    category: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        clauses = []
        params: List[Any] = []
        if status and status != "all":
            if status == "pending":
                clauses.append("k.status != 'completed'")
            else:
                clauses.append("k.status = ?")
                params.append(status)
        if subject_id:
            clauses.append("k.subject_id = ?")
            params.append(int(subject_id))
        if category and category != "all":
            clauses.append("k.category = ?")
            params.append(category)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT k.*, s.name AS subject_name, s.color AS subject_color,
                   t.title AS topic_title,
                   COALESCE((
                       SELECT SUM(ss.actual_minutes) FROM study_sessions ss
                       WHERE ss.task_id = k.id AND ss.status IN ('completed', 'partial')
                   ), 0) AS logged_minutes
            FROM tasks k
            JOIN subjects s ON s.id = k.subject_id
            LEFT JOIN topics t ON t.id = k.topic_id
            {where_sql}
            ORDER BY
                CASE WHEN k.status = 'completed' THEN 1 ELSE 0 END ASC,
                k.deadline ASC,
                CASE k.priority
                    WHEN 'critical' THEN 0
                    WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2
                    ELSE 3
                END ASC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_task(task_id: int, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT k.*, s.name AS subject_name, s.color AS subject_color,
                   t.title AS topic_title,
                   COALESCE((
                       SELECT SUM(ss.actual_minutes) FROM study_sessions ss
                       WHERE ss.task_id = k.id AND ss.status IN ('completed', 'partial')
                   ), 0) AS logged_minutes
            FROM tasks k
            JOIN subjects s ON s.id = k.subject_id
            LEFT JOIN topics t ON t.id = k.topic_id
            WHERE k.id = ?
            """,
            (task_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def create_task(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        status = data.get("status", "pending")
        now = _now_iso()
        completed_at = now if status == "completed" else None
        topic_id = int(data["topic_id"]) if data.get("topic_id") else None
        cursor = conn.execute(
            """
            INSERT INTO tasks (
                title, subject_id, topic_id, description, category,
                deadline, estimated_minutes, difficulty, priority,
                status, missed_count, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                data["title"].strip(),
                int(data["subject_id"]),
                topic_id,
                data.get("description", "").strip(),
                data["category"].strip().lower(),
                data["deadline"].strip(),
                int(data["estimated_minutes"]),
                int(data.get("difficulty", 3)),
                data["priority"].strip().lower(),
                status,
                now,
                completed_at,
            ),
        )
        conn.commit()
        task_id = cursor.lastrowid
    finally:
        conn.close()
    return get_task(task_id, db_path)


def update_task(task_id: int, data: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not existing:
            return None
        new_status = data.get("status", existing["status"]).strip().lower()
        completed_at = existing["completed_at"]
        if new_status == "completed" and existing["status"] != "completed":
            completed_at = _now_iso()
        elif new_status != "completed":
            completed_at = None

        topic_raw = data.get("topic_id", existing["topic_id"])
        topic_id = int(topic_raw) if topic_raw not in (None, "", "null") else None

        conn.execute(
            """
            UPDATE tasks SET
                title = ?, subject_id = ?, topic_id = ?, description = ?,
                category = ?, deadline = ?, estimated_minutes = ?,
                difficulty = ?, priority = ?, status = ?, missed_count = ?,
                completed_at = ?
            WHERE id = ?
            """,
            (
                data.get("title", existing["title"]).strip(),
                int(data.get("subject_id", existing["subject_id"])),
                topic_id,
                data.get("description", existing["description"]).strip(),
                data.get("category", existing["category"]).strip().lower(),
                data.get("deadline", existing["deadline"]).strip(),
                int(data.get("estimated_minutes", existing["estimated_minutes"])),
                int(data.get("difficulty", existing["difficulty"])),
                data.get("priority", existing["priority"]).strip().lower(),
                new_status,
                int(data.get("missed_count", existing["missed_count"])),
                completed_at,
                task_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_task(task_id, db_path)


def delete_task(task_id: int, db_path: Optional[Path] = None) -> bool:
    conn = get_connection(db_path)
    try:
        # Remove future unstarted scheduled sessions linked to this task
        conn.execute(
            "DELETE FROM study_sessions WHERE task_id = ? AND status = 'scheduled'",
            (task_id,),
        )
        cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Study Sessions
# ---------------------------------------------------------------------------

def list_sessions(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        clauses = []
        params: List[Any] = []
        if start_date:
            clauses.append("ss.session_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("ss.session_date <= ?")
            params.append(end_date)
        if status and status != "all":
            clauses.append("ss.status = ?")
            params.append(status)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT ss.*, s.name AS subject_name, s.color AS subject_color,
                   k.category AS task_category, k.deadline AS task_deadline,
                   k.priority AS task_priority, k.difficulty AS task_difficulty
            FROM study_sessions ss
            JOIN subjects s ON s.id = ss.subject_id
            LEFT JOIN tasks k ON k.id = ss.task_id
            {where_sql}
            ORDER BY ss.session_date ASC, ss.start_time ASC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_session(session_id: int, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT ss.*, s.name AS subject_name, s.color AS subject_color,
                   k.topic_id AS task_topic_id, k.estimated_minutes AS task_estimated_minutes
            FROM study_sessions ss
            JOIN subjects s ON s.id = ss.subject_id
            LEFT JOIN tasks k ON k.id = ss.task_id
            WHERE ss.id = ?
            """,
            (session_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def create_session(data: Dict[str, Any], db_path: Optional[Path] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        now = _now_iso()
        cursor = conn.execute(
            """
            INSERT INTO study_sessions (
                task_id, revision_id, subject_id, title, session_date,
                start_time, end_time, planned_minutes, actual_minutes,
                status, session_type, priority_score, priority_reason,
                notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("task_id"),
                data.get("revision_id"),
                int(data["subject_id"]),
                data["title"].strip(),
                data["session_date"],
                data["start_time"],
                data["end_time"],
                int(data["planned_minutes"]),
                int(data.get("actual_minutes", 0)),
                data.get("status", "scheduled"),
                data.get("session_type", "study"),
                float(data.get("priority_score", 0.0)),
                data.get("priority_reason", ""),
                data.get("notes", ""),
                now,
                now,
            ),
        )
        conn.commit()
        session_id = cursor.lastrowid
    finally:
        conn.close()
    return get_session(session_id, db_path)


def clear_future_scheduled_sessions(start_date: str, end_date: str, db_path: Optional[Path] = None) -> int:
    """Delete only unstarted 'scheduled' sessions in the range, keeping logged history intact."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """
            DELETE FROM study_sessions
            WHERE status = 'scheduled' AND session_date >= ? AND session_date <= ?
            """,
            (start_date, end_date),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def update_session_status(
    session_id: int,
    status: str,
    actual_minutes: Optional[int] = None,
    notes: str = "",
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Update a session's outcome and append a record to study_history."""
    session = get_session(session_id, db_path)
    if not session:
        return None

    if actual_minutes is None:
        if status == "completed":
            actual_minutes = session["planned_minutes"]
        elif status == "skipped":
            actual_minutes = 0
        else:
            actual_minutes = session["actual_minutes"]
    actual_minutes = max(0, int(actual_minutes))

    conn = get_connection(db_path)
    try:
        now = _now_iso()
        conn.execute(
            """
            UPDATE study_sessions SET status = ?, actual_minutes = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, actual_minutes, notes, now, session_id),
        )
        # Replace any previous history row for this exact session so edits stay accurate
        conn.execute("DELETE FROM study_history WHERE session_id = ?", (session_id,))
        if status in ("completed", "skipped", "partial"):
            conn.execute(
                """
                INSERT INTO study_history (
                    session_id, subject_id, topic_id, task_id,
                    estimated_minutes, actual_minutes, status, recorded_date, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    session["subject_id"],
                    session.get("task_topic_id"),
                    session.get("task_id"),
                    session["planned_minutes"],
                    actual_minutes,
                    status,
                    session["session_date"],
                    notes,
                    now,
                ),
            )
        # Sync linked revision schedule status if applicable
        if session.get("revision_id"):
            rev_status = "completed" if status == "completed" else ("skipped" if status == "skipped" else "pending")
            completed_at = now if rev_status == "completed" else None
            conn.execute(
                "UPDATE revision_schedules SET status = ?, completed_at = ? WHERE id = ?",
                (rev_status, completed_at, session["revision_id"]),
            )
        # Mark linked task as in_progress if partially worked on
        if session.get("task_id") and status == "partial":
            conn.execute(
                "UPDATE tasks SET status = 'in_progress' WHERE id = ? AND status = 'pending'",
                (session["task_id"],),
            )
        conn.commit()
    finally:
        conn.close()
    return get_session(session_id, db_path)


# ---------------------------------------------------------------------------
# Study History
# ---------------------------------------------------------------------------

def list_study_history(subject_id: Optional[int] = None, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        if subject_id:
            rows = conn.execute(
                """
                SELECT h.*, s.name AS subject_name, s.color AS subject_color
                FROM study_history h
                JOIN subjects s ON s.id = h.subject_id
                WHERE h.subject_id = ?
                ORDER BY h.recorded_date DESC, h.id DESC
                """,
                (subject_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT h.*, s.name AS subject_name, s.color AS subject_color
                FROM study_history h
                JOIN subjects s ON s.id = h.subject_id
                ORDER BY h.recorded_date DESC, h.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Revision Schedules
# ---------------------------------------------------------------------------

def list_revisions(status: Optional[str] = None, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        clause = ""
        params: List[Any] = []
        if status and status != "all":
            clause = "WHERE r.status = ?"
            params.append(status)
        rows = conn.execute(
            f"""
            SELECT r.*, t.title AS topic_title, t.chapter AS topic_chapter,
                   t.difficulty AS topic_difficulty, t.estimated_minutes AS topic_minutes,
                   s.name AS subject_name, s.color AS subject_color
            FROM revision_schedules r
            JOIN topics t ON t.id = r.topic_id
            JOIN subjects s ON s.id = r.subject_id
            {clause}
            ORDER BY r.scheduled_date ASC, r.revision_number ASC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_revision(revision_id: int, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT r.*, t.title AS topic_title, s.name AS subject_name, s.color AS subject_color
            FROM revision_schedules r
            JOIN topics t ON t.id = r.topic_id
            JOIN subjects s ON s.id = r.subject_id
            WHERE r.id = ?
            """,
            (revision_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def create_revision(
    topic_id: int,
    subject_id: int,
    revision_number: int,
    interval_days: int,
    scheduled_date: str,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO revision_schedules (
                topic_id, subject_id, revision_number, interval_days,
                scheduled_date, status, created_at
            ) VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (topic_id, subject_id, revision_number, interval_days, scheduled_date, _now_iso()),
        )
        conn.commit()
        rev_id = cursor.lastrowid
    finally:
        conn.close()
    return get_revision(rev_id, db_path)


def delete_pending_revisions_for_topic(topic_id: int, db_path: Optional[Path] = None) -> int:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM revision_schedules WHERE topic_id = ? AND status = 'pending'",
            (topic_id,),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def update_revision_status(revision_id: int, status: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM revision_schedules WHERE id = ?", (revision_id,)
        ).fetchone()
        if not existing:
            return None
        completed_at = _now_iso() if status == "completed" else None
        conn.execute(
            "UPDATE revision_schedules SET status = ?, completed_at = ? WHERE id = ?",
            (status, completed_at, revision_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_revision(revision_id, db_path)
