"""Central environment-aware configuration for StudySync - AI-Based Study Planner.

Supports two completely separate runtime modes using the same codebase:
  - APP_MODE=demo       : Public interactive demo with isolated per-visitor SQLite workspaces
                          seeded with the engineering curriculum.
  - APP_MODE=production : Blank student experience using a separate persistent production DB,
                          never touching demo workspaces or sample data.

Secrets and deployment paths come from environment variables (see `.env.example`).
"""

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _resolve_path(env_name: str, default_path: Path) -> Path:
    raw = os.environ.get(env_name)
    if not raw or not raw.strip():
        return default_path
    p = Path(raw.strip())
    return p if p.is_absolute() else BASE_DIR / p


# Runtime environment: "demo" or "production"
APP_MODE = os.environ.get("APP_MODE", "demo").strip().lower()
if APP_MODE not in ("demo", "production"):
    APP_MODE = "demo"


def resolve_secret_key(mode: str) -> str:
    """Load SECRET_KEY from environment; fail fast in production if missing."""
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key:
        if mode == "production" and len(env_key) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters in production mode.")
        return env_key
    if mode == "production":
        raise RuntimeError(
            "SECRET_KEY environment variable is required when APP_MODE=production."
        )
    # Local/demo ephemeral cryptographic key (never hardcoded in source code)
    return secrets.token_hex(32)


# Flask settings (safe defaults for public hosting)
SECRET_KEY = resolve_secret_key(APP_MODE)
DEBUG = _env_bool("FLASK_DEBUG", default=False)
SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", default=(APP_MODE == "production"))
MAX_CONTENT_LENGTH = 256 * 1024  # 256 KB max JSON payload

# Optional local-only blank workspace preview route (disabled by default in public demo)
ALLOW_BLANK_PREVIEW = _env_bool("ALLOW_BLANK_PREVIEW", default=False)

# Strictly separated database paths
# Note: existing legacy local DB `data/studysync.db` is preserved untouched.
DATABASE_PATH = DATA_DIR / "studysync.db"
FRESH_DATABASE_PATH = DATA_DIR / "studysync_fresh.db"
DEMO_TEMPLATE_DB = _resolve_path("DEMO_TEMPLATE_DB", DATA_DIR / "studysync_demo_template.db")
DEMO_WORKSPACES_DIR = _resolve_path("DEMO_WORKSPACES_DIR", DATA_DIR / "demo_workspaces")
PROD_DATABASE_PATH = _resolve_path("PROD_DATABASE_PATH", DATA_DIR / "studysync_production.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()  # Reserved for future hosted PostgreSQL

# Demo workspace isolation & abuse-protection guardrails
DEMO_WORKSPACE_TTL_HOURS = max(1, int(os.environ.get("DEMO_WORKSPACE_TTL_HOURS", "24")))
DEMO_MAX_WORKSPACES = max(10, int(os.environ.get("DEMO_MAX_WORKSPACES", "500")))
DEMO_MAX_SUBJECTS = 20
DEMO_MAX_TOPICS = 150
DEMO_MAX_TASKS = 100

# Rate limits (per IP address)
RATE_LIMIT_WRITE_MAX = 60
RATE_LIMIT_WRITE_WINDOW = 60  # seconds
RATE_LIMIT_RESET_MAX = 6
RATE_LIMIT_RESET_WINDOW = 60  # seconds

# Field length limits for input validation
MAX_SHORT_TEXT = 120
MAX_LONG_TEXT = 600

# Default spaced revision intervals (in days after a topic is completed)
DEFAULT_REVISION_INTERVALS = [1, 3, 7]

# Scheduling engine transparent weight parameters
PRIORITY_WEIGHTS = {
    "max_deadline_points": 40,
    "priority_points": {
        "critical": 25,
        "high": 18,
        "medium": 11,
        "low": 5,
    },
    "max_difficulty_points": 20,
    "difficulty_area_bonus": 3,
    "category_points": {
        "examination": 10,
        "assignment": 8,
        "revision": 6,
        "general study": 4,
    },
    "missed_session_bonus_each": 5,
    "missed_session_bonus_cap": 15,
    "max_duration_points": 5,
}

# Adaptive duration adjustment guardrails
ADAPTIVE_MIN_SAMPLES = 2
ADAPTIVE_MIN_FACTOR = 0.75
ADAPTIVE_MAX_FACTOR = 1.60

# Subject badge color palette (deep navy / muted purple / soft academic tones)
SUBJECT_COLORS = [
    "#1E3A5F",  # Deep Navy
    "#6C5CE7",  # Muted Purple
    "#3B82A6",  # Steel Blue
    "#5B6EA6",  # Slate Indigo
    "#2F7D6D",  # Muted Teal
    "#8A5A9E",  # Soft Plum
    "#4A607A",  # Cool Slate
]
