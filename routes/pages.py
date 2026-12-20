"""HTML page routes for StudySync."""

from flask import Blueprint, abort, current_app, redirect, render_template, session, url_for

import config
from database.db import get_connection, init_db
from database.demo_workspaces import create_or_get_workspace

pages_bp = Blueprint("pages", __name__)


def _ensure_visitor_demo_workspace() -> None:
    """Assign an isolated SQLite demo workspace to each visitor on first visit."""
    if current_app.config["APP_MODE"] != "demo":
        return
    if current_app.config["ALLOW_BLANK_PREVIEW"] and session.get("workspace_mode") == "fresh":
        return
    ws_id, _ = create_or_get_workspace(
        workspace_id=session.get("demo_workspace_id"),
        template_path=current_app.config["DEMO_TEMPLATE_DB"],
        workspaces_dir=current_app.config["DEMO_WORKSPACES_DIR"],
        ttl_hours=config.DEMO_WORKSPACE_TTL_HOURS,
        max_workspaces=config.DEMO_MAX_WORKSPACES,
    )
    session["demo_workspace_id"] = ws_id


def _reset_fresh_db() -> None:
    """Ensure the optional local blank preview SQLite DB has empty tables only."""
    fresh_path = current_app.config["FRESH_DATABASE_PATH"]
    init_db(fresh_path)
    conn = get_connection(fresh_path)
    try:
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
    finally:
        conn.close()


@pages_bp.route("/")
def dashboard():
    _ensure_visitor_demo_workspace()
    return render_template("dashboard.html", active_page="dashboard")


@pages_bp.route("/blank")
def blank_dashboard():
    """Optional local-only preview of the blank first-time student view."""
    if current_app.config["APP_MODE"] != "demo" or not current_app.config["ALLOW_BLANK_PREVIEW"]:
        abort(404)
    init_db(current_app.config["FRESH_DATABASE_PATH"])
    session["workspace_mode"] = "fresh"
    return render_template("dashboard.html", active_page="dashboard")


@pages_bp.route("/blank/reset")
def reset_blank_workspace():
    """Clear only the optional local blank preview DB back to empty."""
    if current_app.config["APP_MODE"] != "demo" or not current_app.config["ALLOW_BLANK_PREVIEW"]:
        abort(404)
    _reset_fresh_db()
    session["workspace_mode"] = "fresh"
    return redirect(url_for("pages.blank_dashboard"))


@pages_bp.route("/demo")
def demo_dashboard():
    """Switch back to this visitor's isolated interactive demo workspace."""
    if current_app.config["APP_MODE"] != "demo":
        abort(404)
    session["workspace_mode"] = "demo"
    _ensure_visitor_demo_workspace()
    return redirect(url_for("pages.dashboard"))


@pages_bp.route("/profile")
def profile():
    _ensure_visitor_demo_workspace()
    return render_template("profile.html", active_page="profile")


@pages_bp.route("/subjects")
def subjects():
    _ensure_visitor_demo_workspace()
    return render_template("subjects.html", active_page="subjects")


@pages_bp.route("/tasks")
def tasks():
    _ensure_visitor_demo_workspace()
    return render_template("tasks.html", active_page="tasks")


@pages_bp.route("/scheduler")
def scheduler():
    _ensure_visitor_demo_workspace()
    return render_template("scheduler.html", active_page="scheduler")


@pages_bp.route("/progress")
def progress():
    _ensure_visitor_demo_workspace()
    return render_template("progress.html", active_page="progress")


@pages_bp.route("/revisions")
def revisions():
    _ensure_visitor_demo_workspace()
    return render_template("revisions.html", active_page="revisions")


@pages_bp.route("/analytics")
def analytics():
    _ensure_visitor_demo_workspace()
    return render_template("analytics.html", active_page="analytics")
