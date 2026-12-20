"""Transparent rule-based study scheduling engine.

Separates scheduling logic completely from Flask routes.
Uses clear, documented heuristics:
  - Deadline urgency
  - Student-assigned priority
  - Topic/task difficulty (+ bonus if listed in profile difficulty areas)
  - Task category weight (exam / assignment / revision / general study)
  - Adaptive missed-session boost
  - Remaining estimated study time adjusted by real study history

Guarantees:
  - No overlapping sessions on any day
  - Respects daily available study hours and preferred start/end times
  - Includes automatic breaks between consecutive focus blocks
  - Preserves already completed, partial, or skipped sessions
  - Integrates due spaced-revision sessions into the weekly timetable
"""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import (
    ADAPTIVE_MAX_FACTOR,
    ADAPTIVE_MIN_FACTOR,
    ADAPTIVE_MIN_SAMPLES,
    PRIORITY_WEIGHTS,
)
from database import repositories as repo
from database.db import get_connection
from scheduler.ml_interface import HistoricalRatioEstimator


# ---------------------------------------------------------------------------
# Time conversion & conflict detection helpers
# ---------------------------------------------------------------------------

def time_to_minutes(time_str: str) -> int:
    """Convert 'HH:MM' to minutes since midnight."""
    parts = str(time_str).strip().split(":")
    hours = int(parts[0])
    minutes = int(parts[1])
    return hours * 60 + minutes


def minutes_to_time(total_minutes: int) -> str:
    """Convert minutes since midnight to 'HH:MM'."""
    total_minutes = max(0, min(23 * 60 + 59, int(total_minutes)))
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours:02d}:{minutes:02d}"


def intervals_overlap(start_a: int, end_a: int, start_b: int, end_b: int) -> bool:
    """Return True if two [start, end) intervals overlap."""
    return start_a < end_b and start_b < end_a


def find_next_free_slot(
    busy_intervals: List[Tuple[int, int]],
    day_start: int,
    day_end: int,
    duration_minutes: int,
    break_minutes: int,
) -> Optional[Tuple[int, int]]:
    """Find the earliest conflict-free [start, end) slot inside [day_start, day_end].

    Respects `break_minutes` buffer around existing busy intervals so students
    always get reasonable rest between consecutive sessions.
    """
    sorted_busy = sorted(busy_intervals, key=lambda x: x[0])
    candidate_start = day_start

    while candidate_start + duration_minutes <= day_end:
        candidate_end = candidate_start + duration_minutes
        conflict = None
        for b_start, b_end in sorted_busy:
            # Enforce break gap around occupied blocks
            if intervals_overlap(candidate_start, candidate_end, b_start - break_minutes, b_end + break_minutes):
                conflict = (b_start, b_end)
                break
        if conflict is None:
            return (candidate_start, candidate_end)
        # Jump straight past the conflicting block plus its break buffer
        candidate_start = max(candidate_start + 5, conflict[1] + break_minutes)

    return None


# ---------------------------------------------------------------------------
# History-based duration statistics
# ---------------------------------------------------------------------------

def get_subject_history_stats(db_path: Optional[Path] = None) -> Dict[int, Dict[str, Any]]:
    """Aggregate completed and partial study history per subject from SQLite."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT subject_id,
                   COUNT(*) AS sample_count,
                   SUM(estimated_minutes) AS total_estimated,
                   SUM(actual_minutes) AS total_actual
            FROM study_history
            WHERE status IN ('completed', 'partial')
              AND estimated_minutes > 0
              AND actual_minutes > 0
            GROUP BY subject_id
            """
        ).fetchall()
        return {
            r["subject_id"]: {
                "sample_count": r["sample_count"],
                "total_estimated": r["total_estimated"],
                "total_actual": r["total_actual"],
            }
            for r in rows
        }
    finally:
        conn.close()


def build_duration_estimator(db_path: Optional[Path] = None) -> HistoricalRatioEstimator:
    """Create the active rule-based duration estimator from real database logs."""
    stats = get_subject_history_stats(db_path)
    return HistoricalRatioEstimator(
        subject_stats=stats,
        min_samples=ADAPTIVE_MIN_SAMPLES,
        min_factor=ADAPTIVE_MIN_FACTOR,
        max_factor=ADAPTIVE_MAX_FACTOR,
    )


# ---------------------------------------------------------------------------
# Transparent rule-based priority scoring
# ---------------------------------------------------------------------------

def compute_task_priority_score(
    task: Dict[str, Any],
    reference_date: date,
    difficulty_areas: str = "",
) -> Tuple[float, str]:
    """Calculate a transparent priority score and explanation string for a task."""
    reasons = []
    score = 0.0

    # 1. Deadline urgency (0 - 40 pts)
    try:
        deadline_dt = date.fromisoformat(task["deadline"])
        days_left = (deadline_dt - reference_date).days
    except (ValueError, TypeError):
        days_left = 14

    if days_left < 0:
        d_pts = 40
        reasons.append(f"Overdue {abs(days_left)}d (+{d_pts})")
    elif days_left == 0:
        d_pts = 38
        reasons.append(f"Due today (+{d_pts})")
    elif days_left <= 2:
        d_pts = 32
        reasons.append(f"Due in {days_left}d (+{d_pts})")
    elif days_left <= 5:
        d_pts = 24
        reasons.append(f"Due in {days_left}d (+{d_pts})")
    elif days_left <= 10:
        d_pts = 16
        reasons.append(f"Due in {days_left}d (+{d_pts})")
    elif days_left <= 14:
        d_pts = 10
        reasons.append(f"Due in {days_left}d (+{d_pts})")
    else:
        d_pts = 5
        reasons.append(f"Due in {days_left}d (+{d_pts})")
    score += d_pts

    # 2. Student priority (0 - 25 pts)
    prio = str(task.get("priority", "medium")).lower()
    p_pts = PRIORITY_WEIGHTS["priority_points"].get(prio, 11)
    score += p_pts
    reasons.append(f"{prio.title()} priority (+{p_pts})")

    # 3. Topic/task difficulty (0 - 20 pts)
    diff = max(1, min(5, int(task.get("difficulty", 3))))
    diff_pts = round((diff / 5.0) * PRIORITY_WEIGHTS["max_difficulty_points"], 1)
    score += diff_pts
    reasons.append(f"Diff {diff}/5 (+{diff_pts:g})")

    # Optional bonus if task or subject matches profile's academic difficulty areas
    if difficulty_areas:
        keywords = [k.strip().lower() for k in difficulty_areas.split(",") if k.strip()]
        haystack = f"{task.get('title', '')} {task.get('subject_name', '')} {task.get('topic_title', '')}".lower()
        if any(kw in haystack for kw in keywords):
            bonus = PRIORITY_WEIGHTS["difficulty_area_bonus"]
            score += bonus
            reasons.append(f"Focus area (+{bonus})")

    # 4. Category weight (0 - 10 pts)
    cat = str(task.get("category", "general study")).lower()
    c_pts = PRIORITY_WEIGHTS["category_points"].get(cat, 4)
    score += c_pts
    reasons.append(f"{cat.title()} (+{c_pts})")

    # 5. Adaptive missed-session boost (0 - 15 pts)
    missed = int(task.get("missed_count", 0) or 0)
    if missed > 0:
        m_pts = min(
            missed * PRIORITY_WEIGHTS["missed_session_bonus_each"],
            PRIORITY_WEIGHTS["missed_session_bonus_cap"],
        )
        score += m_pts
        reasons.append(f"Missed x{missed} (+{m_pts})")

    # 6. Estimated completion time factor (0 - 5 pts)
    remaining = max(0, int(task.get("estimated_minutes", 60)) - int(task.get("logged_minutes", 0) or 0))
    t_pts = round(min(PRIORITY_WEIGHTS["max_duration_points"], remaining / 40.0), 1)
    if t_pts > 0:
        score += t_pts
        reasons.append(f"Size (+{t_pts:g})")

    return round(score, 1), " · ".join(reasons)


# ---------------------------------------------------------------------------
# Weekly timetable generator
# ---------------------------------------------------------------------------

def generate_weekly_schedule(
    start_date: Optional[date] = None,
    days: int = 7,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Generate a conflict-free weekly timetable from live SQLite data.

    Clears only unstarted 'scheduled' sessions in [start_date, start_date + days - 1]
    while preserving any completed, skipped, or partial sessions.
    """
    anchor = start_date if start_date else date.today()
    end_date = anchor + timedelta(days=days - 1)
    start_iso = anchor.isoformat()
    end_iso = end_date.isoformat()

    profile = repo.get_profile(db_path) or {
        "daily_study_hours": 4.0,
        "preferred_start_time": "09:00",
        "preferred_end_time": "20:00",
        "session_duration_minutes": 50,
        "break_duration_minutes": 10,
        "difficulty_areas": "",
    }

    daily_budget_min = max(30, int(round(float(profile["daily_study_hours"]) * 60)))
    day_start_min = time_to_minutes(profile.get("preferred_start_time", "09:00"))
    day_end_min = time_to_minutes(profile.get("preferred_end_time", "20:00"))
    if day_end_min - day_start_min < 60:
        day_start_min, day_end_min = 9 * 60, 21 * 60

    block_size = max(25, min(120, int(profile.get("session_duration_minutes", 50))))
    break_size = max(5, min(30, int(profile.get("break_duration_minutes", 10))))
    diff_areas = profile.get("difficulty_areas", "")

    # 1. Remove only unstarted future scheduled blocks inside the target window
    repo.clear_future_scheduled_sessions(start_iso, end_iso, db_path)

    # 2. Load locked sessions (completed / partial / skipped) so we NEVER overlap them
    existing_sessions = repo.list_sessions(start_date=start_iso, end_date=end_iso, db_path=db_path)
    day_busy: Dict[str, List[Tuple[int, int]]] = {}
    day_used_minutes: Dict[str, int] = {}
    for offset in range(days):
        d_str = (anchor + timedelta(days=offset)).isoformat()
        day_busy[d_str] = []
        day_used_minutes[d_str] = 0

    for sess in existing_sessions:
        d_str = sess["session_date"]
        if d_str in day_busy:
            day_busy[d_str].append((time_to_minutes(sess["start_time"]), time_to_minutes(sess["end_time"])))
            day_used_minutes[d_str] += int(sess["planned_minutes"])

    # 3. Build historical duration estimator
    estimator = build_duration_estimator(db_path)

    # 4. Schedule due spaced-revision items on their target date (or nearest following free day)
    pending_revs = repo.list_revisions(status="pending", db_path=db_path)
    created_sessions: List[Dict[str, Any]] = []
    unscheduled_items: List[Dict[str, Any]] = []

    for rev in pending_revs:
        if rev["scheduled_date"] > end_iso:
            continue
        target_d = max(anchor, date.fromisoformat(rev["scheduled_date"]))
        rev_duration = min(30, block_size)
        placed = False
        for offset in range(days):
            cand_date = target_d + timedelta(days=offset)
            if cand_date > end_date:
                break
            d_str = cand_date.isoformat()
            if day_used_minutes[d_str] + rev_duration > daily_budget_min:
                continue
            slot = find_next_free_slot(day_busy[d_str], day_start_min, day_end_min, rev_duration, break_size)
            if slot:
                s_start, s_end = slot
                sess = repo.create_session(
                    {
                        "task_id": None,
                        "revision_id": rev["id"],
                        "subject_id": rev["subject_id"],
                        "title": f"Revision #{rev['revision_number']}: {rev['topic_title']}",
                        "session_date": d_str,
                        "start_time": minutes_to_time(s_start),
                        "end_time": minutes_to_time(s_end),
                        "planned_minutes": rev_duration,
                        "status": "scheduled",
                        "session_type": "revision",
                        "priority_score": 55.0,
                        "priority_reason": f"Spaced revision ({rev['interval_days']}d interval after topic completion)",
                    },
                    db_path,
                )
                day_busy[d_str].append(slot)
                day_used_minutes[d_str] += rev_duration
                created_sessions.append(sess)
                placed = True
                break
        if not placed:
            unscheduled_items.append({"title": rev["topic_title"], "type": "revision", "remaining_minutes": rev_duration})

    # 5. Prepare pending tasks with transparent priority score & history-adjusted duration
    pending_tasks = repo.list_tasks(status="pending", db_path=db_path)
    task_queue: List[Dict[str, Any]] = []
    duration_adjustments: Dict[int, Dict[str, Any]] = {}

    for task in pending_tasks:
        base_remaining = max(0, int(task["estimated_minutes"]) - int(task.get("logged_minutes", 0) or 0))
        if base_remaining <= 0:
            continue
        est = estimator.estimate_minutes(
            base_minutes=base_remaining,
            subject_id=task["subject_id"],
            difficulty=task["difficulty"],
            category=task["category"],
        )
        duration_adjustments[task["subject_id"]] = estimator.get_factor(task["subject_id"])
        score, reason = compute_task_priority_score(task, anchor, difficulty_areas=diff_areas)
        if est["applied"]:
            reason = f"{reason} · Hist adj {est['factor']:.2f}x"
        task_queue.append(
            {
                "task": task,
                "score": score,
                "reason": reason,
                "remaining_minutes": est["adjusted_minutes"],
                "base_remaining": base_remaining,
                "factor": est["factor"],
            }
        )

    # Sort highest priority first (tie-break by earlier deadline)
    task_queue.sort(key=lambda x: (-x["score"], x["task"]["deadline"]))

    # 6. Allocate sessions across days with subject interleaving (avoid burnout!)
    for offset in range(days):
        curr_date = anchor + timedelta(days=offset)
        d_str = curr_date.isoformat()
        tasks_scheduled_today: Dict[int, int] = {}
        last_subject_id: Optional[int] = None

        while day_used_minutes[d_str] + 20 <= daily_budget_min:
            # Pick highest-priority unfinished task, preferring variety & respecting max 2 blocks/day
            candidates = [item for item in task_queue if item["remaining_minutes"] > 0]
            if not candidates:
                break

            preferred = [
                c for c in candidates
                if tasks_scheduled_today.get(c["task"]["id"], 0) < 2
                and c["task"]["subject_id"] != last_subject_id
            ]
            if not preferred:
                preferred = [c for c in candidates if tasks_scheduled_today.get(c["task"]["id"], 0) < 2]
            if not preferred:
                # Only allow a 3rd block for the same task if its deadline is very soon (<= 2 days)
                urgent = [
                    c for c in candidates
                    if (date.fromisoformat(c["task"]["deadline"]) - curr_date).days <= 2
                ]
                preferred = urgent if urgent else []
            if not preferred:
                break

            chosen = preferred[0]
            budget_left = daily_budget_min - day_used_minutes[d_str]
            duration = min(block_size, chosen["remaining_minutes"], budget_left)
            if duration < 20:
                break

            slot = find_next_free_slot(day_busy[d_str], day_start_min, day_end_min, duration, break_size)
            if not slot:
                break

            s_start, s_end = slot
            task = chosen["task"]
            sess = repo.create_session(
                {
                    "task_id": task["id"],
                    "revision_id": None,
                    "subject_id": task["subject_id"],
                    "title": task["title"],
                    "session_date": d_str,
                    "start_time": minutes_to_time(s_start),
                    "end_time": minutes_to_time(s_end),
                    "planned_minutes": duration,
                    "status": "scheduled",
                    "session_type": "study",
                    "priority_score": chosen["score"],
                    "priority_reason": chosen["reason"],
                },
                db_path,
            )
            day_busy[d_str].append(slot)
            day_used_minutes[d_str] += duration
            chosen["remaining_minutes"] -= duration
            tasks_scheduled_today[task["id"]] = tasks_scheduled_today.get(task["id"], 0) + 1
            last_subject_id = task["subject_id"]
            created_sessions.append(sess)

    # Record any task time that couldn't fit inside the 7-day window
    for item in task_queue:
        if item["remaining_minutes"] > 0:
            unscheduled_items.append(
                {
                    "task_id": item["task"]["id"],
                    "title": item["task"]["title"],
                    "type": "task",
                    "remaining_minutes": item["remaining_minutes"],
                }
            )

    return {
        "start_date": start_iso,
        "end_date": end_iso,
        "sessions_created": len(created_sessions),
        "unscheduled_items": unscheduled_items,
        "total_planned_minutes": sum(s["planned_minutes"] for s in created_sessions),
        "duration_adjustments": duration_adjustments,
        "sessions": created_sessions,
    }
