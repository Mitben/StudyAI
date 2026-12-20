"""Real SQLite-backed analytics for StudySync.

Every metric is computed directly from stored records. No fabricated
performance percentages or examination-result predictions are produced.
"""

from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from database import repositories as repo
from database.db import get_connection
from scheduler.adaptive import get_duration_adjustment_report


def get_dashboard_summary(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Compute real-time summary stats for the main Dashboard."""
    today = date.today()
    today_str = today.isoformat()
    week_start = (today - timedelta(days=6)).isoformat()

    profile = repo.get_profile(db_path)
    subjects = repo.list_subjects(db_path)
    tasks = repo.list_tasks(status="all", db_path=db_path)
    today_sessions = repo.list_sessions(start_date=today_str, end_date=today_str, db_path=db_path)
    recent_sessions = repo.list_sessions(start_date=week_start, end_date=today_str, db_path=db_path)
    revisions = repo.list_revisions(status="pending", db_path=db_path)

    pending_tasks = [t for t in tasks if t["status"] != "completed"]
    completed_tasks = [t for t in tasks if t["status"] == "completed"]
    upcoming_deadlines = [
        t for t in pending_tasks
        if t["deadline"] >= today_str
    ][:5]
    overdue_tasks = [t for t in pending_tasks if t["deadline"] < today_str]

    due_revisions_today = [r for r in revisions if r["scheduled_date"] <= today_str]

    # Actual vs planned minutes over the last 7 days
    weekly_planned = sum(s["planned_minutes"] for s in recent_sessions)
    weekly_actual = sum(s["actual_minutes"] for s in recent_sessions)

    # Daily actual study minutes for last 7 days chart
    daily_labels: List[str] = []
    daily_actual: List[float] = []
    daily_planned: List[float] = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        d_str = d.isoformat()
        daily_labels.append(d.strftime("%a %d"))
        day_sess = [s for s in recent_sessions if s["session_date"] == d_str]
        daily_actual.append(round(sum(s["actual_minutes"] for s in day_sess) / 60.0, 2))
        daily_planned.append(round(sum(s["planned_minutes"] for s in day_sess) / 60.0, 2))

    # Syllabus completion
    total_topics = sum(s["total_topics"] for s in subjects)
    completed_topics = sum(s["completed_topics"] for s in subjects)
    overall_syllabus_pct = round((completed_topics / total_topics) * 100, 1) if total_topics > 0 else 0.0

    # Today's completion
    today_completed = sum(1 for s in today_sessions if s["status"] == "completed")

    return {
        "profile": profile,
        "today_date": today_str,
        "today_sessions": today_sessions,
        "today_completed_count": today_completed,
        "today_total_count": len(today_sessions),
        "pending_tasks_count": len(pending_tasks),
        "completed_tasks_count": len(completed_tasks),
        "overdue_tasks_count": len(overdue_tasks),
        "due_revisions_count": len(due_revisions_today),
        "upcoming_deadlines": upcoming_deadlines,
        "subjects": subjects,
        "overall_syllabus_pct": overall_syllabus_pct,
        "total_topics": total_topics,
        "completed_topics": completed_topics,
        "weekly_planned_hours": round(weekly_planned / 60.0, 2),
        "weekly_actual_hours": round(weekly_actual / 60.0, 2),
        "weekly_chart": {
            "labels": daily_labels,
            "actual_hours": daily_actual,
            "planned_hours": daily_planned,
        },
    }


def get_full_analytics(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Compute comprehensive metrics for the Analytics & Readiness Dashboard."""
    today = date.today()
    today_str = today.isoformat()

    subjects = repo.list_subjects(db_path)
    tasks = repo.list_tasks(status="all", db_path=db_path)
    all_sessions = repo.list_sessions(db_path=db_path)
    revisions = repo.list_revisions(status="all", db_path=db_path)
    adjustments = get_duration_adjustment_report(db_path)

    # 1. Syllabus completion
    total_topics = sum(s["total_topics"] for s in subjects)
    completed_topics = sum(s["completed_topics"] for s in subjects)
    overall_completion = round((completed_topics / total_topics) * 100, 1) if total_topics > 0 else 0.0

    # 2. Completed vs pending tasks
    completed_tasks = sum(1 for t in tasks if t["status"] == "completed")
    in_progress_tasks = sum(1 for t in tasks if t["status"] == "in_progress")
    pending_tasks = sum(1 for t in tasks if t["status"] == "pending")

    # 3. Upcoming 7-day workload (hours from tasks due in next 7 days + scheduled sessions)
    next_7_days = [(today + timedelta(days=i)) for i in range(7)]
    workload_labels = [d.strftime("%a %d") for d in next_7_days]
    workload_hours = []
    for d in next_7_days:
        d_str = d.isoformat()
        mins = sum(
            s["planned_minutes"] for s in all_sessions
            if s["session_date"] == d_str and s["status"] in ("scheduled", "completed", "partial")
        )
        workload_hours.append(round(mins / 60.0, 2))

    # 4. Study consistency (past 14 days: days with actual study > 0)
    past_14 = [(today - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    active_days = 0
    trend_labels = []
    trend_actual_hours = []
    trend_planned_hours = []
    for d_str in past_14:
        d_obj = date.fromisoformat(d_str)
        trend_labels.append(d_obj.strftime("%b %d"))
        day_s = [s for s in all_sessions if s["session_date"] == d_str]
        act_m = sum(s["actual_minutes"] for s in day_s)
        plan_m = sum(s["planned_minutes"] for s in day_s)
        if act_m > 0:
            active_days += 1
        trend_actual_hours.append(round(act_m / 60.0, 2))
        trend_planned_hours.append(round(plan_m / 60.0, 2))

    consistency_pct = round((active_days / 14.0) * 100, 1)

    # 5. Session outcome counts (completed, partial, skipped, scheduled)
    session_counts = {"completed": 0, "partial": 0, "skipped": 0, "scheduled": 0}
    total_planned_all = 0
    total_actual_logged = 0
    for s in all_sessions:
        st = s["status"]
        if st in session_counts:
            session_counts[st] += 1
        if st in ("completed", "partial", "skipped"):
            total_planned_all += s["planned_minutes"]
            total_actual_logged += s["actual_minutes"]

    # 6. Subject-wise planned vs actual minutes
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT s.id, s.name, s.color,
                   COALESCE(SUM(CASE WHEN ss.status IN ('completed','partial','skipped') THEN ss.planned_minutes ELSE 0 END), 0) AS planned_min,
                   COALESCE(SUM(CASE WHEN ss.status IN ('completed','partial') THEN ss.actual_minutes ELSE 0 END), 0) AS actual_min
            FROM subjects s
            LEFT JOIN study_sessions ss ON ss.subject_id = s.id
            GROUP BY s.id
            ORDER BY s.name ASC
            """
        ).fetchall()
        subject_time = [dict(r) for r in rows]
    finally:
        conn.close()

    # 7. Revision summary
    rev_completed = sum(1 for r in revisions if r["status"] == "completed")
    rev_pending = sum(1 for r in revisions if r["status"] == "pending")
    rev_due = sum(1 for r in revisions if r["status"] == "pending" and r["scheduled_date"] <= today_str)

    # 8. Task category breakdown
    category_counts = {"examination": 0, "assignment": 0, "revision": 0, "general study": 0}
    for t in tasks:
        cat = t["category"]
        if cat in category_counts:
            category_counts[cat] += 1

    return {
        "syllabus": {
            "total_topics": total_topics,
            "completed_topics": completed_topics,
            "overall_pct": overall_completion,
            "by_subject": subjects,
        },
        "tasks": {
            "completed": completed_tasks,
            "in_progress": in_progress_tasks,
            "pending": pending_tasks,
            "total": len(tasks),
            "by_category": category_counts,
        },
        "sessions": {
            "counts": session_counts,
            "logged_planned_hours": round(total_planned_all / 60.0, 2),
            "logged_actual_hours": round(total_actual_logged / 60.0, 2),
        },
        "consistency": {
            "active_days_14": active_days,
            "total_days": 14,
            "consistency_pct": consistency_pct,
        },
        "upcoming_workload": {
            "labels": workload_labels,
            "hours": workload_hours,
            "total_hours": round(sum(workload_hours), 2),
        },
        "trends_14d": {
            "labels": trend_labels,
            "actual_hours": trend_actual_hours,
            "planned_hours": trend_planned_hours,
        },
        "subject_time": subject_time,
        "revisions": {
            "completed": rev_completed,
            "pending": rev_pending,
            "due_now": rev_due,
        },
        "duration_adjustments": adjustments,
    }
