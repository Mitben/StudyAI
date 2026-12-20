"""RESTful JSON API routes for StudySync with strict validation & isolation."""

from datetime import date, timedelta
import sqlite3
from typing import Optional

from flask import Blueprint, abort, current_app, jsonify, request, session

import config
from analytics.metrics import get_dashboard_summary, get_full_analytics
from database import repositories as repo
from database.demo_workspaces import create_or_get_workspace, reset_visitor_workspace
from scheduler.adaptive import get_duration_adjustment_report, reschedule_unfinished_session
from scheduler.engine import compute_task_priority_score, generate_weekly_schedule, time_to_minutes
from scheduler.revision import (
    get_configured_intervals,
    parse_intervals,
    rebuild_pending_revisions,
    schedule_revisions_for_topic,
)
from security import is_valid_hex_color, sanitize_text, validate_length

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _is_demo_mode() -> bool:
    return current_app.config.get("APP_MODE", "demo") == "demo"


def _db_path():
    """Resolve the active SQLite database strictly according to runtime mode.

    - production : ALWAYS returns the isolated production DB.
    - demo       : Returns this visitor's own isolated workspace DB (never shared),
                   or the optional local fresh preview DB only if explicitly enabled.
    """
    if not _is_demo_mode():
        return current_app.config["PROD_DATABASE_PATH"]

    if current_app.config.get("ALLOW_BLANK_PREVIEW") and session.get("workspace_mode") == "fresh":
        return current_app.config["FRESH_DATABASE_PATH"]

    ws_id, ws_path = create_or_get_workspace(
        workspace_id=session.get("demo_workspace_id"),
        template_path=current_app.config["DEMO_TEMPLATE_DB"],
        workspaces_dir=current_app.config["DEMO_WORKSPACES_DIR"],
        ttl_hours=config.DEMO_WORKSPACE_TTL_HOURS,
        max_workspaces=config.DEMO_MAX_WORKSPACES,
    )
    session["demo_workspace_id"] = ws_id
    return ws_path


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _check_rate_limit(bucket: str, max_requests: int, window_seconds: int):
    limiter = current_app.extensions.get("rate_limiter")
    if not limiter:
        return None
    allowed, retry_after = limiter.allow(f"{bucket}:{_client_ip()}", max_requests, window_seconds)
    if not allowed:
        resp = jsonify(
            {
                "ok": False,
                "error": f"Too many requests. Please wait {retry_after} second(s) and try again.",
            }
        )
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry_after)
        return resp
    return None


@api_bp.before_request
def enforce_write_rate_limit():
    if request.method in ("POST", "PUT", "DELETE") and request.path != "/api/demo/reset":
        limited = _check_rate_limit("write", config.RATE_LIMIT_WRITE_MAX, config.RATE_LIMIT_WRITE_WINDOW)
        if limited is not None:
            return limited
    return None


def _validate_time_hhmm(value: str) -> bool:
    try:
        parts = str(value).strip().split(":")
        if len(parts) != 2:
            return False
        h, m = int(parts[0]), int(parts[1])
        return 0 <= h <= 23 and 0 <= m <= 59
    except (ValueError, TypeError):
        return False


def _validate_date_iso(value: str) -> bool:
    try:
        date.fromisoformat(str(value).strip())
        return True
    except (ValueError, TypeError):
        return False


def _json_error(message: str, status_code: int = 400):
    return jsonify({"ok": False, "error": message}), status_code


def _get_payload() -> dict:
    payload = request.get_json(silent=True)
    return payload if isinstance(payload, dict) else {}


def _validate_task_payload(data: dict, partial: bool = False) -> Optional[str]:
    if not partial or "title" in data:
        err = validate_length(data.get("title"), "Task name", config.MAX_SHORT_TEXT, required=True)
        if err:
            return err
    if "description" in data:
        err = validate_length(data.get("description"), "Description", config.MAX_LONG_TEXT, required=False)
        if err:
            return err
    if not partial or "subject_id" in data:
        try:
            if not data.get("subject_id") or int(data.get("subject_id")) <= 0:
                return "Please select an associated subject."
        except (ValueError, TypeError):
            return "Please select a valid subject."
    if not partial or "category" in data:
        valid_cats = ("assignment", "examination", "revision", "general study")
        if str(data.get("category", "")).strip().lower() not in valid_cats:
            return "Category must be assignment, examination, revision, or general study."
    if not partial or "deadline" in data:
        if not _validate_date_iso(data.get("deadline", "")):
            return "Deadline must be a valid date (YYYY-MM-DD)."
    if not partial or "estimated_minutes" in data:
        try:
            mins = int(data.get("estimated_minutes", 0))
            if mins < 15 or mins > 1200:
                return "Estimated completion time must be between 15 and 1200 minutes."
        except (ValueError, TypeError):
            return "Estimated completion time must be a valid number of minutes."
    if not partial or "difficulty" in data:
        try:
            diff = int(data.get("difficulty", 3))
            if diff < 1 or diff > 5:
                return "Difficulty level must be between 1 and 5."
        except (ValueError, TypeError):
            return "Difficulty level must be a number from 1 to 5."
    if not partial or "priority" in data:
        if str(data.get("priority", "")).strip().lower() not in ("low", "medium", "high", "critical"):
            return "Priority must be low, medium, high, or critical."
    if "status" in data:
        if str(data.get("status", "")).strip().lower() not in ("pending", "in_progress", "completed"):
            return "Status must be pending, in_progress, or completed."
    return None


# ---------------------------------------------------------------------------
# Dashboard & Analytics
# ---------------------------------------------------------------------------

@api_bp.route("/dashboard", methods=["GET"])
def api_dashboard():
    return jsonify({"ok": True, "data": get_dashboard_summary(_db_path())})


@api_bp.route("/analytics", methods=["GET"])
def api_analytics():
    return jsonify({"ok": True, "data": get_full_analytics(_db_path())})


# ---------------------------------------------------------------------------
# Student Profile
# ---------------------------------------------------------------------------

@api_bp.route("/profile", methods=["GET"])
def api_get_profile():
    return jsonify({"ok": True, "data": repo.get_profile(_db_path())})


@api_bp.route("/profile", methods=["PUT", "POST"])
def api_save_profile():
    data = _get_payload()
    for field, label, max_len, req in [
        ("name", "Student name", config.MAX_SHORT_TEXT, True),
        ("academic_year", "Academic year", config.MAX_SHORT_TEXT, True),
        ("course", "Course or degree", config.MAX_SHORT_TEXT, True),
        ("subjects_summary", "Subjects summary", config.MAX_LONG_TEXT, False),
        ("preferred_timings_label", "Preferred timing label", 60, False),
        ("target_grades", "Target grades", config.MAX_SHORT_TEXT, False),
        ("difficulty_areas", "Difficulty areas", config.MAX_LONG_TEXT, False),
    ]:
        if req or field in data:
            err = validate_length(data.get(field), label, max_len, required=req)
            if err:
                return _json_error(err)

    try:
        hours = float(data.get("daily_study_hours", 4.0))
        if hours < 0.5 or hours > 14:
            return _json_error("Daily available study hours must be between 0.5 and 14.")
    except (ValueError, TypeError):
        return _json_error("Daily available study hours must be a valid number.")

    start_t = str(data.get("preferred_start_time", "09:00")).strip()
    end_t = str(data.get("preferred_end_time", "20:00")).strip()
    if not _validate_time_hhmm(start_t) or not _validate_time_hhmm(end_t):
        return _json_error("Preferred start and end times must be in HH:MM format.")
    if time_to_minutes(end_t) - time_to_minutes(start_t) < 60:
        return _json_error("Preferred study window must span at least 1 hour.")

    try:
        sess_dur = int(data.get("session_duration_minutes", 50))
        break_dur = int(data.get("break_duration_minutes", 10))
        if sess_dur < 25 or sess_dur > 120:
            return _json_error("Focus session length must be between 25 and 120 minutes.")
        if break_dur < 5 or break_dur > 30:
            return _json_error("Break length must be between 5 and 30 minutes.")
    except (ValueError, TypeError):
        return _json_error("Session and break durations must be integers.")

    intervals = parse_intervals(data.get("revision_intervals", "1,3,7"))
    data["revision_intervals"] = ",".join(str(x) for x in intervals)

    profile = repo.save_profile(data, _db_path())
    return jsonify({"ok": True, "message": "Student profile saved successfully.", "data": profile})


# ---------------------------------------------------------------------------
# Subjects & Topics (Syllabus Management)
# ---------------------------------------------------------------------------

@api_bp.route("/subjects", methods=["GET"])
def api_list_subjects():
    return jsonify({"ok": True, "data": repo.list_subjects(_db_path())})


@api_bp.route("/subjects", methods=["POST"])
def api_create_subject():
    data = _get_payload()
    err = validate_length(data.get("name"), "Subject name", config.MAX_SHORT_TEXT, required=True)
    if err:
        return _json_error(err)
    err = validate_length(data.get("code"), "Subject code", 20, required=False)
    if err:
        return _json_error(err)
    err = validate_length(data.get("target_grade"), "Target grade", 30, required=False)
    if err:
        return _json_error(err)
    if data.get("color") and not is_valid_hex_color(data.get("color")):
        return _json_error("Accent color must be a valid hex color (e.g., #6C5CE7).")
    try:
        diff = int(data.get("difficulty_level", 3))
        if diff < 1 or diff > 5:
            return _json_error("Difficulty level must be between 1 and 5.")
    except (ValueError, TypeError):
        return _json_error("Difficulty level must be a number from 1 to 5.")

    db_path = _db_path()
    if _is_demo_mode() and len(repo.list_subjects(db_path)) >= config.DEMO_MAX_SUBJECTS:
        return _json_error(f"Demo workspace limit reached ({config.DEMO_MAX_SUBJECTS} subjects max).", 400)

    try:
        subject = repo.create_subject(data, db_path)
        return jsonify({"ok": True, "message": f"Subject '{subject['name']}' added.", "data": subject}), 201
    except sqlite3.IntegrityError:
        return _json_error(f"A subject named '{sanitize_text(data.get('name'), config.MAX_SHORT_TEXT)}' already exists.", 409)


@api_bp.route("/subjects/<int:subject_id>", methods=["PUT"])
def api_update_subject(subject_id: int):
    data = _get_payload()
    if "name" in data:
        err = validate_length(data.get("name"), "Subject name", config.MAX_SHORT_TEXT, required=True)
        if err:
            return _json_error(err)
    if data.get("color") and not is_valid_hex_color(data.get("color")):
        return _json_error("Accent color must be a valid hex color (e.g., #6C5CE7).")
    try:
        subject = repo.update_subject(subject_id, data, _db_path())
    except sqlite3.IntegrityError:
        return _json_error("Another subject with that name already exists.", 409)
    if not subject:
        return _json_error("Subject not found.", 404)
    return jsonify({"ok": True, "message": "Subject updated.", "data": subject})


@api_bp.route("/subjects/<int:subject_id>", methods=["DELETE"])
def api_delete_subject(subject_id: int):
    deleted = repo.delete_subject(subject_id, _db_path())
    if not deleted:
        return _json_error("Subject not found.", 404)
    return jsonify({"ok": True, "message": "Subject and its related topics/tasks deleted."})


@api_bp.route("/topics", methods=["GET"])
def api_list_topics():
    subj_id = request.args.get("subject_id", type=int)
    return jsonify({"ok": True, "data": repo.list_topics(subject_id=subj_id, db_path=_db_path())})


@api_bp.route("/topics", methods=["POST"])
def api_create_topic():
    data = _get_payload()
    if not data.get("subject_id"):
        return _json_error("Please select a subject.")
    err = validate_length(data.get("title"), "Topic title", config.MAX_SHORT_TEXT, required=True)
    if err:
        return _json_error(err)
    err = validate_length(data.get("chapter"), "Chapter / Unit", config.MAX_SHORT_TEXT, required=False)
    if err:
        return _json_error(err)
    db_path = _db_path()
    try:
        subj_id = int(data["subject_id"])
    except (ValueError, TypeError):
        return _json_error("Selected subject is invalid.")
    if not repo.get_subject(subj_id, db_path):
        return _json_error("Selected subject does not exist.", 404)
    try:
        diff = int(data.get("difficulty", 3))
        est = int(data.get("estimated_minutes", 60))
        if diff < 1 or diff > 5:
            return _json_error("Topic difficulty must be between 1 and 5.")
        if est < 10 or est > 600:
            return _json_error("Estimated duration must be between 10 and 600 minutes.")
    except (ValueError, TypeError):
        return _json_error("Difficulty and duration must be valid numbers.")

    if _is_demo_mode() and len(repo.list_topics(db_path=db_path)) >= config.DEMO_MAX_TOPICS:
        return _json_error(f"Demo workspace limit reached ({config.DEMO_MAX_TOPICS} topics max).", 400)

    topic = repo.create_topic(data, db_path)
    return jsonify({"ok": True, "message": f"Topic '{topic['title']}' added.", "data": topic}), 201


@api_bp.route("/topics/<int:topic_id>", methods=["PUT"])
def api_update_topic(topic_id: int):
    data = _get_payload()
    if "title" in data:
        err = validate_length(data.get("title"), "Topic title", config.MAX_SHORT_TEXT, required=True)
        if err:
            return _json_error(err)
    db_path = _db_path()
    before = repo.get_topic(topic_id, db_path)
    if not before:
        return _json_error("Topic not found.", 404)

    updated = repo.update_topic(topic_id, data, db_path)
    revisions_created = []

    if before["is_completed"] == 0 and updated["is_completed"] == 1:
        intervals = get_configured_intervals(db_path)
        revisions_created = schedule_revisions_for_topic(
            topic_id=updated["id"],
            subject_id=updated["subject_id"],
            intervals=intervals,
            db_path=db_path,
        )
        msg = (
            f"Topic marked completed! Scheduled {len(revisions_created)} spaced revision(s) "
            f"at +{', +'.join(str(d) for d in intervals)} day(s)."
        )
    elif before["is_completed"] == 1 and updated["is_completed"] == 0:
        repo.delete_pending_revisions_for_topic(topic_id, db_path)
        msg = "Topic marked incomplete and pending revisions cleared."
    else:
        msg = "Topic updated."

    return jsonify(
        {
            "ok": True,
            "message": msg,
            "data": updated,
            "revisions_scheduled": revisions_created,
        }
    )


@api_bp.route("/topics/<int:topic_id>", methods=["DELETE"])
def api_delete_topic(topic_id: int):
    if not repo.delete_topic(topic_id, _db_path()):
        return _json_error("Topic not found.", 404)
    return jsonify({"ok": True, "message": "Topic deleted."})


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

@api_bp.route("/tasks", methods=["GET"])
def api_list_tasks():
    status = request.args.get("status", "all")
    subj_id = request.args.get("subject_id", type=int)
    category = request.args.get("category", "all")
    db_path = _db_path()
    tasks = repo.list_tasks(status=status, subject_id=subj_id, category=category, db_path=db_path)
    profile = repo.get_profile(db_path) or {}
    today = date.today()
    for t in tasks:
        score, reason = compute_task_priority_score(t, today, profile.get("difficulty_areas", ""))
        t["priority_score"] = score
        t["priority_reason"] = reason
    return jsonify({"ok": True, "data": tasks})


@api_bp.route("/tasks", methods=["POST"])
def api_create_task():
    data = _get_payload()
    err = _validate_task_payload(data, partial=False)
    if err:
        return _json_error(err)
    db_path = _db_path()
    if not repo.get_subject(int(data["subject_id"]), db_path):
        return _json_error("Selected subject does not exist.", 404)
    if _is_demo_mode() and len(repo.list_tasks(status="all", db_path=db_path)) >= config.DEMO_MAX_TASKS:
        return _json_error(f"Demo workspace limit reached ({config.DEMO_MAX_TASKS} tasks max).", 400)

    task = repo.create_task(data, db_path)
    return jsonify(
        {
            "ok": True,
            "message": f"Task '{task['title']}' created. Regenerate schedule to include it in your timetable.",
            "data": task,
        }
    ), 201


@api_bp.route("/tasks/<int:task_id>", methods=["PUT"])
def api_update_task(task_id: int):
    data = _get_payload()
    err = _validate_task_payload(data, partial=True)
    if err:
        return _json_error(err)
    task = repo.update_task(task_id, data, _db_path())
    if not task:
        return _json_error("Task not found.", 404)
    return jsonify({"ok": True, "message": "Task updated.", "data": task})


@api_bp.route("/tasks/<int:task_id>", methods=["DELETE"])
def api_delete_task(task_id: int):
    if not repo.delete_task(task_id, _db_path()):
        return _json_error("Task not found.", 404)
    return jsonify({"ok": True, "message": "Task deleted and its unstarted sessions removed."})


# ---------------------------------------------------------------------------
# Personalized Study Scheduler & Adaptive Scheduling
# ---------------------------------------------------------------------------

@api_bp.route("/schedule", methods=["GET"])
def api_get_schedule():
    start_str = request.args.get("start_date")
    days = request.args.get("days", default=7, type=int)
    days = max(1, min(14, days))
    start_d = date.fromisoformat(start_str) if start_str and _validate_date_iso(start_str) else date.today()
    end_d = start_d + timedelta(days=days - 1)
    db_path = _db_path()
    sessions = repo.list_sessions(start_date=start_d.isoformat(), end_date=end_d.isoformat(), db_path=db_path)
    adjustments = get_duration_adjustment_report(db_path)
    profile = repo.get_profile(db_path)
    return jsonify(
        {
            "ok": True,
            "data": {
                "start_date": start_d.isoformat(),
                "end_date": end_d.isoformat(),
                "days": days,
                "sessions": sessions,
                "duration_adjustments": adjustments,
                "profile": profile,
            },
        }
    )


@api_bp.route("/schedule/generate", methods=["POST"])
def api_generate_schedule():
    data = _get_payload()
    start_str = data.get("start_date")
    try:
        days = int(data.get("days", 7))
    except (ValueError, TypeError):
        return _json_error("Days must be a valid integer between 1 and 14.")
    days = max(1, min(14, days))
    start_d = date.fromisoformat(start_str) if start_str and _validate_date_iso(start_str) else date.today()

    result = generate_weekly_schedule(start_date=start_d, days=days, db_path=_db_path())
    msg = (
        f"Generated {result['sessions_created']} conflict-free study session(s) "
        f"({round(result['total_planned_minutes'] / 60, 1)} hrs) from {result['start_date']} to {result['end_date']}."
    )
    if result["unscheduled_items"]:
        msg += f" {len(result['unscheduled_items'])} item(s) could not fit within your daily hour budget."
    return jsonify({"ok": True, "message": msg, "data": result})


@api_bp.route("/schedule/adapt/<int:session_id>", methods=["POST"])
def api_adapt_session(session_id: int):
    result = reschedule_unfinished_session(session_id, db_path=_db_path())
    if not result["rescheduled"]:
        return _json_error(result["reason"], 400)
    return jsonify({"ok": True, "message": result["reason"], "data": result})


@api_bp.route("/adaptive/report", methods=["GET"])
def api_adaptive_report():
    return jsonify({"ok": True, "data": get_duration_adjustment_report(_db_path())})


# ---------------------------------------------------------------------------
# Study Sessions & Progress Tracker
# ---------------------------------------------------------------------------

@api_bp.route("/sessions", methods=["GET"])
def api_list_sessions():
    start_d = request.args.get("start_date")
    end_d = request.args.get("end_date")
    status = request.args.get("status", "all")
    return jsonify(
        {
            "ok": True,
            "data": repo.list_sessions(start_date=start_d, end_date=end_d, status=status, db_path=_db_path()),
        }
    )


@api_bp.route("/sessions/<int:session_id>/status", methods=["PUT"])
def api_update_session_status(session_id: int):
    data = _get_payload()
    status = str(data.get("status", "")).strip().lower()
    if status not in ("scheduled", "completed", "skipped", "partial"):
        return _json_error("Status must be scheduled, completed, skipped, or partial.")

    actual_minutes = data.get("actual_minutes")
    if actual_minutes is not None and actual_minutes != "":
        try:
            actual_minutes = int(actual_minutes)
            if actual_minutes < 0 or actual_minutes > 600:
                return _json_error("Actual minutes must be between 0 and 600.")
        except (ValueError, TypeError):
            return _json_error("Actual minutes must be a valid integer.")
    else:
        actual_minutes = None

    err = validate_length(data.get("notes"), "Notes", config.MAX_LONG_TEXT, required=False)
    if err:
        return _json_error(err)
    notes = sanitize_text(data.get("notes"), config.MAX_LONG_TEXT)
    auto_reschedule = bool(data.get("auto_reschedule", False))

    db_path = _db_path()
    updated = repo.update_session_status(session_id, status, actual_minutes, notes, db_path=db_path)
    if not updated:
        return _json_error("Study session not found.", 404)

    reschedule_info = None
    msg = f"Session marked as {status}."
    if auto_reschedule and status in ("skipped", "partial"):
        reschedule_info = reschedule_unfinished_session(session_id, db_path=db_path)
        if reschedule_info["rescheduled"]:
            msg += f" Adaptive scheduler: {reschedule_info['reason']}"
        else:
            msg += f" ({reschedule_info['reason']})"

    return jsonify(
        {
            "ok": True,
            "message": msg,
            "data": updated,
            "adaptive_reschedule": reschedule_info,
        }
    )


@api_bp.route("/history", methods=["GET"])
def api_list_history():
    subj_id = request.args.get("subject_id", type=int)
    return jsonify({"ok": True, "data": repo.list_study_history(subject_id=subj_id, db_path=_db_path())})


# ---------------------------------------------------------------------------
# Spaced Revision Planner
# ---------------------------------------------------------------------------

@api_bp.route("/revisions", methods=["GET"])
def api_list_revisions():
    status = request.args.get("status", "all")
    db_path = _db_path()
    intervals = get_configured_intervals(db_path)
    return jsonify(
        {
            "ok": True,
            "data": {
                "intervals": intervals,
                "revisions": repo.list_revisions(status=status, db_path=db_path),
            },
        }
    )


@api_bp.route("/revisions/<int:revision_id>/status", methods=["PUT"])
def api_update_revision_status(revision_id: int):
    data = _get_payload()
    status = str(data.get("status", "")).strip().lower()
    if status not in ("pending", "completed", "skipped"):
        return _json_error("Revision status must be pending, completed, or skipped.")
    updated = repo.update_revision_status(revision_id, status, _db_path())
    if not updated:
        return _json_error("Revision item not found.", 404)
    return jsonify({"ok": True, "message": f"Revision marked as {status}.", "data": updated})


@api_bp.route("/revisions/config", methods=["PUT"])
def api_update_revision_config():
    data = _get_payload()
    raw = data.get("intervals", "")
    intervals = parse_intervals(raw)
    if not intervals:
        return _json_error("Provide at least one valid positive day interval (e.g., 1,3,7).")

    db_path = _db_path()
    profile = repo.get_profile(db_path)
    if profile:
        profile["revision_intervals"] = ",".join(str(x) for x in intervals)
        repo.save_profile(profile, db_path)

    count = 0
    if data.get("rebuild_pending", True):
        count = rebuild_pending_revisions(intervals, db_path)

    return jsonify(
        {
            "ok": True,
            "message": f"Revision intervals updated to {', '.join(str(d) + 'd' for d in intervals)}. Rebuilt {count} pending revision(s).",
            "data": {"intervals": intervals, "rebuilt_count": count},
        }
    )


# ---------------------------------------------------------------------------
# Visitor-Scoped Demo Reset (DEMO MODE ONLY)
# ---------------------------------------------------------------------------

@api_bp.route("/demo/reset", methods=["POST"])
def api_reset_demo():
    """Restore ONLY the requesting visitor's isolated demo workspace."""
    if not _is_demo_mode():
        abort(404)

    limited = _check_rate_limit("demo_reset", config.RATE_LIMIT_RESET_MAX, config.RATE_LIMIT_RESET_WINDOW)
    if limited is not None:
        return limited

    ws_id, _ = reset_visitor_workspace(
        workspace_id=session.get("demo_workspace_id"),
        template_path=current_app.config["DEMO_TEMPLATE_DB"],
        workspaces_dir=current_app.config["DEMO_WORKSPACES_DIR"],
    )
    session["demo_workspace_id"] = ws_id
    session["workspace_mode"] = "demo"
    return jsonify(
        {
            "ok": True,
            "message": "Your demo workspace has been restored to the original engineering sample data.",
        }
    )
