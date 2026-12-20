"""Engineering curriculum demonstration seed data for StudySync.

Creates a realistic first-year engineering student workspace containing:
  1. Engineering Mathematics
  2. Engineering Chemistry
  3. Introduction to CSE
  4. Kannada Kali
  5. Design Thinking
  6. Engineering Graphics

Used exclusively to populate the DEMO environment's template database and
isolated per-visitor demo workspaces. Never seeded into production databases.
"""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from database.db import get_connection, init_db
from database import repositories as repo
from scheduler.revision import schedule_revisions_for_topic


def seed_demo_data(db_path: Optional[Path] = None, force_reset: bool = False) -> bool:
    """Populate a demo SQLite database with the engineering sample curriculum.

    Returns True if demo data was inserted, False if existing data was kept.
    """
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        if force_reset:
            conn.executescript(
                """
                DELETE FROM study_history;
                DELETE FROM study_sessions;
                DELETE FROM revision_schedules;
                DELETE FROM tasks;
                DELETE FROM topics;
                DELETE FROM subjects;
                DELETE FROM student_profiles;
                """
            )
            conn.commit()
        else:
            existing = conn.execute("SELECT COUNT(*) AS c FROM student_profiles").fetchone()["c"]
            if existing > 0:
                return False
    finally:
        conn.close()

    today = date.today()
    iso = lambda d: d.isoformat()
    now_iso = datetime.now().isoformat(timespec="seconds")

    # 1. Sample student profile (clearly generic demo persona, no real student data)
    repo.save_profile(
        {
            "name": "Demo Student",
            "academic_year": "1st Year (Semester I)",
            "course": "B.E. / B.Tech First Year Engineering",
            "daily_study_hours": 4.0,
            "preferred_start_time": "09:00",
            "preferred_end_time": "20:00",
            "preferred_timings_label": "Morning & Early Evening",
            "target_grades": "8.5+ SGPA (A / A+ across core subjects)",
            "difficulty_areas": "Differential Calculus, Orthographic Projections, Python Functions",
            "session_duration_minutes": 50,
            "break_duration_minutes": 10,
            "revision_intervals": "1,3,7",
        },
        db_path,
    )

    # 2. Required 6-subject engineering demo curriculum
    subject_specs = [
        ("Engineering Mathematics", "MA101", "#1E3A5F", "A+", 5),
        ("Engineering Chemistry", "CH102", "#2F7D6D", "A", 4),
        ("Introduction to CSE", "CS103", "#6C5CE7", "A+", 4),
        ("Kannada Kali", "KA104", "#8A5A9E", "A", 2),
        ("Design Thinking", "DT105", "#3B82A6", "A+", 3),
        ("Engineering Graphics", "EG106", "#5B6EA6", "A", 4),
    ]
    subjects = {}
    for name, code, color, grade, diff in subject_specs:
        subjects[code] = repo.create_subject(
            {
                "name": name,
                "code": code,
                "color": color,
                "target_grade": grade,
                "difficulty_level": diff,
            },
            db_path,
        )

    # 3. Chapters & Topics across all 6 subjects
    topic_specs = [
        # Engineering Mathematics
        ("MA101", "Module 1: Differential Calculus", "Taylor & Maclaurin Series", 4, 70, True),
        ("MA101", "Module 1: Differential Calculus", "Partial Derivatives & Jacobians", 5, 85, False),
        ("MA101", "Module 2: Linear Algebra", "Eigenvalues & Eigenvectors", 4, 75, False),
        # Engineering Chemistry
        ("CH102", "Module 1: Electrochemistry", "Nernst Equation & Reference Electrodes", 3, 60, True),
        ("CH102", "Module 2: Corrosion & Control", "Electrochemical Theory of Corrosion", 3, 55, False),
        ("CH102", "Module 3: Energy Devices", "Lithium-Ion Batteries & Fuel Cells", 3, 50, False),
        # Introduction to CSE
        ("CS103", "Module 1: Computing Basics", "Number Systems & Logic Gates", 2, 45, True),
        ("CS103", "Module 2: Problem Solving", "Flowcharts & Pseudocode", 3, 50, True),
        ("CS103", "Module 3: Python Programming", "Loops, Lists & Functions", 4, 80, False),
        # Kannada Kali
        ("KA104", "Unit 1: Conversational Kannada", "Basic Greetings & Everyday Phrases", 2, 35, True),
        ("KA104", "Unit 2: Script & Vocabulary", "Vowels, Consonants & Simple Words", 2, 40, False),
        ("KA104", "Unit 3: Reading Practice", "Short Dialogues & Numbers", 2, 40, False),
        # Design Thinking
        ("DT105", "Stage 1: Empathize & Define", "User Interviews & Empathy Maps", 2, 45, True),
        ("DT105", "Stage 2: Ideate & Prototype", "Brainstorming & Low-Fidelity Prototypes", 3, 55, False),
        ("DT105", "Stage 3: Test & Iterate", "Usability Testing & Feedback Loops", 2, 45, False),
        # Engineering Graphics
        ("EG106", "Module 1: Projections", "Orthographic Projections of Points & Lines", 4, 80, False),
        ("EG106", "Module 2: Solids", "Projections of Prisms & Pyramids", 5, 90, False),
        ("EG106", "Module 3: Isometric Views", "Conversion of Orthographic to Isometric", 4, 70, False),
    ]

    completed_topics = []
    topic_map = {}
    for code, chapter, title, diff, est, done in topic_specs:
        t = repo.create_topic(
            {
                "subject_id": subjects[code]["id"],
                "chapter": chapter,
                "title": title,
                "difficulty": diff,
                "estimated_minutes": est,
            },
            db_path,
        )
        if done:
            t = repo.update_topic(t["id"], {"is_completed": 1}, db_path)
            completed_topics.append(t)
        topic_map[title] = t

    # 4. Seed spaced revisions for recently completed topics (demo visibility)
    if len(completed_topics) >= 3:
        schedule_revisions_for_topic(
            completed_topics[0]["id"],
            completed_topics[0]["subject_id"],
            intervals=[1, 3, 7],
            base_date=today - timedelta(days=3),
            db_path=db_path,
        )
        schedule_revisions_for_topic(
            completed_topics[1]["id"],
            completed_topics[1]["subject_id"],
            intervals=[1, 3, 7],
            base_date=today - timedelta(days=1),
            db_path=db_path,
        )
        schedule_revisions_for_topic(
            completed_topics[2]["id"],
            completed_topics[2]["subject_id"],
            intervals=[1, 3, 7],
            base_date=today,
            db_path=db_path,
        )
        for rev in repo.list_revisions(db_path=db_path):
            if rev["scheduled_date"] < iso(today):
                repo.update_revision_status(rev["id"], "completed", db_path)

    # 5. Sample tasks across all 6 engineering subjects
    task_specs = [
        (
            "Partial Derivatives Problem Set",
            "MA101",
            "Partial Derivatives & Jacobians",
            "Solve 15 practice problems on chain rule and Jacobians before the internal test.",
            "examination",
            iso(today + timedelta(days=2)),
            120,
            5,
            "critical",
            "pending",
        ),
        (
            "Orthographic Projection Drawing Sheet 2",
            "EG106",
            "Orthographic Projections of Points & Lines",
            "Complete front, top, and side views on A3 sheet with proper dimensioning.",
            "assignment",
            iso(today + timedelta(days=3)),
            110,
            4,
            "high",
            "pending",
        ),
        (
            "Python Loops & Functions Lab Prep",
            "CS103",
            "Loops, Lists & Functions",
            "Practice list comprehensions, nested loops, and modular functions for lab exam.",
            "general study",
            iso(today + timedelta(days=4)),
            95,
            4,
            "high",
            "pending",
        ),
        (
            "Corrosion Mechanisms Summary Notes",
            "CH102",
            "Electrochemical Theory of Corrosion",
            "Prepare concise notes on galvanic and pitting corrosion prevention methods.",
            "revision",
            iso(today + timedelta(days=5)),
            65,
            3,
            "medium",
            "pending",
        ),
        (
            "Empathy Map & Prototype Pitch Deck",
            "DT105",
            "Brainstorming & Low-Fidelity Prototypes",
            "Draft 6 slides summarizing user interview findings and low-fidelity prototype.",
            "assignment",
            iso(today + timedelta(days=6)),
            75,
            3,
            "medium",
            "pending",
        ),
        (
            "Kannada Script & Vocabulary Practice",
            "KA104",
            "Vowels, Consonants & Simple Words",
            "Practice writing vowels (Swaragalu) and 20 everyday campus phrases.",
            "general study",
            iso(today + timedelta(days=7)),
            50,
            2,
            "low",
            "pending",
        ),
        (
            "Taylor Series Practice Quiz",
            "MA101",
            "Taylor & Maclaurin Series",
            "Completed expansion practice questions for Unit 1.",
            "examination",
            iso(today - timedelta(days=1)),
            55,
            4,
            "high",
            "completed",
        ),
    ]

    for title, code, topic_title, desc, cat, deadline, est, diff, prio, status in task_specs:
        repo.create_task(
            {
                "title": title,
                "subject_id": subjects[code]["id"],
                "topic_id": topic_map[topic_title]["id"] if topic_title in topic_map else None,
                "description": desc,
                "category": cat,
                "deadline": deadline,
                "estimated_minutes": est,
                "difficulty": diff,
                "priority": prio,
                "status": status,
            },
            db_path,
        )

    # 6. Realistic past study history (last 5 days) to demonstrate adaptive duration & analytics
    # Engineering Mathematics intentionally runs ~1.25x longer than estimated to showcase adaptive adjustment.
    past_sessions = [
        (-5, "MA101", "Taylor Series Derivations", "09:00", "09:50", 50, 64, "completed"),
        (-5, "CH102", "Nernst Equation Numericals", "10:00", "10:50", 50, 48, "completed"),
        (-4, "CS103", "Number Systems Conversion Drill", "09:00", "09:50", 50, 45, "completed"),
        (-4, "MA101", "Maclaurin Expansion Exercises", "10:00", "10:50", 50, 61, "completed"),
        (-3, "KA104", "Basic Kannada Greetings Practice", "14:00", "14:50", 50, 38, "completed"),
        (-3, "DT105", "User Interview Synthesis", "15:00", "15:50", 50, 46, "completed"),
        (-2, "EG106", "Line Projection Basics", "09:00", "09:50", 50, 62, "partial"),
        (-2, "CS103", "Pseudocode & Flowchart Practice", "10:00", "10:50", 50, 50, "completed"),
        (-1, "CH102", "Reference Electrodes Review", "09:00", "09:50", 50, 0, "skipped"),
        (-1, "EG106", "First-Angle Projection Notes", "10:00", "10:50", 50, 58, "completed"),
    ]

    conn = get_connection(db_path)
    try:
        for offset, code, title, start_t, end_t, planned, actual, status in past_sessions:
            d_str = iso(today + timedelta(days=offset))
            cur = conn.execute(
                """
                INSERT INTO study_sessions (
                    task_id, revision_id, subject_id, title, session_date,
                    start_time, end_time, planned_minutes, actual_minutes,
                    status, session_type, priority_score, priority_reason,
                    notes, created_at, updated_at
                ) VALUES (NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, 'study', 0, 'Demo completed history', 'Sample session', ?, ?)
                """,
                (
                    subjects[code]["id"],
                    title,
                    d_str,
                    start_t,
                    end_t,
                    planned,
                    actual,
                    status,
                    now_iso,
                    now_iso,
                ),
            )
            sess_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO study_history (
                    session_id, subject_id, topic_id, task_id,
                    estimated_minutes, actual_minutes, status, recorded_date, notes, created_at
                ) VALUES (?, ?, NULL, NULL, ?, ?, ?, ?, 'Sample history entry', ?)
                """,
                (sess_id, subjects[code]["id"], planned, actual, status, d_str, now_iso),
            )
        conn.commit()
    finally:
        conn.close()

    # 7. Generate initial conflict-free 7-day timetable from the actual tasks & revisions
    from scheduler.engine import generate_weekly_schedule
    generate_weekly_schedule(start_date=today, days=7, db_path=db_path)

    return True
