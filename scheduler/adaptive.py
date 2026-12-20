"""Adaptive scheduling engine.

Handles two core adaptive behaviors:
1. When a student misses or partially completes a session:
   - Identifies the unfinished minutes.
   - Increments the task's `missed_count` and recalculates priority score.
   - Searches remaining conflict-free availability over the next 7 days.
   - Inserts an `adaptive_reschedule` session without causing timetable overlaps.
2. Uses recorded study history (actual vs estimated minutes) to report and
   apply duration adjustment factors per subject.
"""

from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from database import repositories as repo
from scheduler.engine import (
    build_duration_estimator,
    compute_task_priority_score,
    find_next_free_slot,
    minutes_to_time,
    time_to_minutes,
)


def reschedule_unfinished_session(
    session_id: int,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Adaptively reschedule unfinished minutes from a skipped or partial session."""
    session = repo.get_session(session_id, db_path)
    if not session:
        return {"rescheduled": False, "reason": "Session not found."}

    if session["status"] not in ("skipped", "partial"):
        return {
            "rescheduled": False,
            "reason": "Only skipped or partially completed sessions can be rescheduled.",
        }

    unfinished_minutes = max(0, int(session["planned_minutes"]) - int(session.get("actual_minutes", 0)))
    if unfinished_minutes < 15:
        return {
            "rescheduled": False,
            "reason": f"Only {unfinished_minutes} minute(s) remained — too short to require a separate block.",
        }

    profile = repo.get_profile(db_path) or {
        "daily_study_hours": 4.0,
        "preferred_start_time": "09:00",
        "preferred_end_time": "20:00",
        "break_duration_minutes": 10,
        "difficulty_areas": "",
    }

    daily_budget_min = max(30, int(round(float(profile["daily_study_hours"]) * 60)))
    day_start_min = time_to_minutes(profile.get("preferred_start_time", "09:00"))
    day_end_min = time_to_minutes(profile.get("preferred_end_time", "20:00"))
    break_size = max(5, min(30, int(profile.get("break_duration_minutes", 10))))

    # Recalculate priority if linked to a task
    priority_score = float(session.get("priority_score", 50.0))
    priority_reason = "Adaptively rescheduled from missed session"
    if session.get("task_id"):
        task = repo.get_task(session["task_id"], db_path)
        if task and task["status"] != "completed":
            new_missed = int(task.get("missed_count", 0)) + 1
            task = repo.update_task(task["id"], {"missed_count": new_missed}, db_path)
            priority_score, calc_reason = compute_task_priority_score(
                task,
                reference_date=date.today(),
                difficulty_areas=profile.get("difficulty_areas", ""),
            )
            priority_reason = f"Adaptive boost · {calc_reason}"

    # Start searching from max(today, day after missed session)
    today = date.today()
    sess_date = date.fromisoformat(session["session_date"])
    search_start = max(today, sess_date + timedelta(days=1)) if sess_date < today else today

    # Try up to 10 days ahead to guarantee finding a conflict-free slot
    for offset in range(10):
        cand_date = search_start + timedelta(days=offset)
        d_str = cand_date.isoformat()
        day_sessions = repo.list_sessions(start_date=d_str, end_date=d_str, db_path=db_path)
        busy = [(time_to_minutes(s["start_time"]), time_to_minutes(s["end_time"])) for s in day_sessions]
        used = sum(int(s["planned_minutes"]) for s in day_sessions)

        # Allow slight adaptive flexibility (+30m) only if normal budget is tight and it's urgent
        effective_budget = daily_budget_min + (30 if offset >= 2 else 0)
        if used + unfinished_minutes > effective_budget:
            continue

        slot = find_next_free_slot(busy, day_start_min, day_end_min, unfinished_minutes, break_size)
        if slot:
            s_start, s_end = slot
            new_session = repo.create_session(
                {
                    "task_id": session.get("task_id"),
                    "revision_id": session.get("revision_id"),
                    "subject_id": session["subject_id"],
                    "title": f"{session['title']} (Rescheduled)" if "(Rescheduled)" not in session["title"] else session["title"],
                    "session_date": d_str,
                    "start_time": minutes_to_time(s_start),
                    "end_time": minutes_to_time(s_end),
                    "planned_minutes": unfinished_minutes,
                    "status": "scheduled",
                    "session_type": "adaptive_reschedule",
                    "priority_score": priority_score,
                    "priority_reason": priority_reason,
                    "notes": f"Rescheduled from {session['session_date']} ({session['status']}).",
                },
                db_path,
            )
            return {
                "rescheduled": True,
                "new_session": new_session,
                "priority_score": priority_score,
                "reason": (
                    f"Rescheduled {unfinished_minutes} min to {d_str} "
                    f"({new_session['start_time']}–{new_session['end_time']}) with priority {priority_score}."
                ),
            }

    return {
        "rescheduled": False,
        "reason": "No conflict-free slot found in the next 10 days. Consider increasing daily study hours.",
    }


def get_duration_adjustment_report(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Return transparent per-subject duration adjustment ratios based on real SQLite history."""
    estimator = build_duration_estimator(db_path)
    subjects = repo.list_subjects(db_path)
    report = []
    for subj in subjects:
        info = estimator.get_factor(subj["id"])
        report.append(
            {
                "subject_id": subj["id"],
                "subject_name": subj["name"],
                "subject_code": subj["code"],
                "color": subj["color"],
                "factor": info["factor"],
                "sample_count": info["sample_count"],
                "avg_estimated": info.get("avg_estimated", 0),
                "avg_actual": info.get("avg_actual", 0),
                "applied": info["applied"],
                "reason": info["reason"],
            }
        )
    return report
