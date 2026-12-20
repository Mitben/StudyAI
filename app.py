"""Main Flask application factory and entry point for StudySync.

Supports two independent runtime modes controlled via `APP_MODE`:
  - demo       : Isolated per-visitor SQLite demo workspaces seeded with the
                 engineering curriculum (`data/demo_workspaces/<uuid>.db`).
  - production : Separate persistent production database starting completely blank
                 (ready for individual student registration/login).
"""

from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, session

import config
from database.db import init_db
from database.demo_workspaces import ensure_template_db
from routes.api import api_bp
from routes.pages import pages_bp
from security import SlidingWindowRateLimiter, apply_security_headers


def create_app(
    app_mode: Optional[str] = None,
    db_path: Optional[Path] = None,
    fresh_db_path: Optional[Path] = None,
    demo_template_db: Optional[Path] = None,
    demo_workspaces_dir: Optional[Path] = None,
    allow_blank_preview: Optional[bool] = None,
    seed_if_empty: bool = True,
) -> Flask:
    """Create and configure the StudySync Flask application."""
    mode = (app_mode or config.APP_MODE).strip().lower()
    if mode not in ("demo", "production"):
        mode = "demo"

    app = Flask(__name__)
    app.config["APP_MODE"] = mode
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        config.SESSION_COOKIE_SECURE if app_mode is None else (mode == "production")
    )
    app.config["ALLOW_BLANK_PREVIEW"] = (
        config.ALLOW_BLANK_PREVIEW if allow_blank_preview is None else bool(allow_blank_preview)
    )

    # Strictly separate database locations per environment
    if mode == "production":
        prod_path = Path(db_path) if db_path else config.PROD_DATABASE_PATH
        app.config["DATABASE_PATH"] = prod_path
        app.config["PROD_DATABASE_PATH"] = prod_path
        app.config["DEMO_TEMPLATE_DB"] = None
        app.config["DEMO_WORKSPACES_DIR"] = None
        app.config["FRESH_DATABASE_PATH"] = None
        # Production ALWAYS starts blank — never seed demo data into production!
        init_db(prod_path)
    else:
        if db_path:
            base_dir = Path(db_path).parent
            tmpl_path = Path(demo_template_db) if demo_template_db else Path(db_path)
            ws_dir = Path(demo_workspaces_dir) if demo_workspaces_dir else base_dir / "demo_workspaces"
            fresh_path = Path(fresh_db_path) if fresh_db_path else base_dir / "studysync_fresh.db"
        else:
            tmpl_path = Path(demo_template_db) if demo_template_db else config.DEMO_TEMPLATE_DB
            ws_dir = Path(demo_workspaces_dir) if demo_workspaces_dir else config.DEMO_WORKSPACES_DIR
            fresh_path = Path(fresh_db_path) if fresh_db_path else config.FRESH_DATABASE_PATH

        app.config["DATABASE_PATH"] = tmpl_path
        app.config["DEMO_TEMPLATE_DB"] = tmpl_path
        app.config["DEMO_WORKSPACES_DIR"] = ws_dir
        app.config["FRESH_DATABASE_PATH"] = fresh_path
        app.config["PROD_DATABASE_PATH"] = None

        ws_dir.mkdir(parents=True, exist_ok=True)
        if seed_if_empty:
            ensure_template_db(tmpl_path)
        else:
            init_db(tmpl_path)

        if app.config["ALLOW_BLANK_PREVIEW"]:
            init_db(fresh_path)

    # Shared lightweight per-IP rate limiter for public demo abuse protection
    app.extensions["rate_limiter"] = SlidingWindowRateLimiter()

    # Register blueprints
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)

    @app.after_request
    def add_headers(response):
        return apply_security_headers(response)

    @app.context_processor
    def inject_workspace_mode():
        is_demo = app.config["APP_MODE"] == "demo"
        is_fresh = is_demo and app.config["ALLOW_BLANK_PREVIEW"] and session.get("workspace_mode") == "fresh"
        return {
            "app_mode": app.config["APP_MODE"],
            "is_demo_mode": is_demo,
            "is_fresh_mode": is_fresh,
            "allow_blank_preview": app.config["ALLOW_BLANK_PREVIEW"],
        }

    @app.errorhandler(404)
    def handle_not_found(err):
        return jsonify({"ok": False, "error": "Resource not found."}), 404

    @app.errorhandler(413)
    def handle_payload_too_large(err):
        return jsonify({"ok": False, "error": "Request payload is too large."}), 413

    @app.errorhandler(429)
    def handle_rate_limit(err):
        return jsonify({"ok": False, "error": "Too many requests. Please wait a moment and try again."}), 429

    @app.errorhandler(500)
    def handle_server_error(err):
        return jsonify({"ok": False, "error": "An internal server error occurred."}), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=config.DEBUG, port=5000)
