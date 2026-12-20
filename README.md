# StudySync – AI-Based Study Planner

StudySync is a lightweight, modular college Capstone web application built with **HTML5, CSS3, JavaScript, Python Flask, SQLite, Chart.js, and Lucide Icons**.

It provides a transparent, beginner-friendly **rule-based scheduling engine** with **adaptive history-based duration adjustment**, **conflict-free weekly timetable generation**, and **spaced revision planning** — structured cleanly so a real machine-learning duration model can be integrated later without rewriting the app.

---

## Quick Start (Run Locally)

1. **Install dependency** (only Flask is required!):
   ```bash
   pip install -r requirements.txt
   ```
2. **Start the application**:
   ```bash
   python app.py
   ```
3. **Open in your browser**:
   `http://127.0.0.1:5000`

On the very first launch, StudySync automatically creates `data/studysync.db`, initializes all SQLite tables with foreign keys, and loads realistic Capstone demonstration data (which you can reset anytime using **Reset Demo Data** in the sidebar).

## Running Automated Tests

No extra packages are needed — tests use Python's built-in `unittest` module:

```bash
python -m unittest discover -s tests -v
```

---

## Folder Structure

```text
IDEA/
├── app.py                  # Flask application factory & entry point
├── config.py               # Centralized config & rule-based weights
├── requirements.txt        # Minimal dependency list (Flask)
├── data/
│   └── studysync.db        # Auto-created SQLite database
├── database/
│   ├── db.py               # Connection helper & schema (init_db)
│   ├── repositories.py     # Parameterized SQL CRUD functions
│   └── seed.py             # Demo dataset + reset helper
├── scheduler/
│   ├── engine.py           # Rule-based priority scorer & conflict-free slot packer
│   ├── adaptive.py         # Adaptive missed-session rescheduling & history ratios
│   ├── revision.py         # Configurable spaced revision planner (default 1,3,7d)
│   └── ml_interface.py     # Clean interface for future ML duration prediction (no fake ML)
├── analytics/
│   └── metrics.py          # Real DB-derived dashboard & analytics calculations
├── routes/
│   ├── pages.py            # HTML template routes
│   └── api.py              # Validated REST JSON API endpoints
├── templates/              # Jinja2 HTML views (8 full working pages)
├── static/
│   ├── css/style.css       # Modern minimal design system (navy & muted purple)
│   └── js/                 # Clean modular JS per page
└── tests/                  # Automated unit & Flask integration tests
```

---

## Database Design (SQLite)

All relationships use explicit foreign keys (`PRAGMA foreign_keys = ON`):

- `student_profiles` — name, academic year, course, daily hours, preferred start/end window, focus block/break length, target grades, difficulty areas, configurable revision intervals.
- `subjects` — subject name, code, accent color, target grade, difficulty level.
- `topics` — chapters & topics linked to `subjects`, estimated study duration, difficulty, completion state & timestamp.
- `tasks` — assignments, examinations, revisions, and general study tasks linked to `subjects` (and optionally `topics`), deadline, estimated minutes, difficulty, priority, status, and `missed_count`.
- `study_sessions` — scheduled/completed/partial/skipped timetable blocks with exact `start_time`, `end_time`, `planned_minutes`, `actual_minutes`, `priority_score`, and transparent `priority_reason`.
- `study_history` — recorded `(estimated_minutes, actual_minutes)` per subject used for adaptive time estimation.
- `revision_schedules` — spaced revision follow-ups (`revision_number`, `interval_days`, `scheduled_date`, `status`) linked to `topics` and `subjects`.

---

## Scheduling Algorithm & Adaptive Logic

1. **Transparent Priority Score** (`scheduler/engine.py`):
   - **Deadline urgency** (0–40 pts)
   - **Student priority** (5–25 pts: Low/Medium/High/Critical)
   - **Difficulty weight** (4–20 pts + optional +3 focus-area bonus matching profile)
   - **Category weight** (4–10 pts: Exam > Assignment > Revision > General Study)
   - **Missed-session adaptive boost** (+5 pts per miss, capped at +15 pts)
   - **Estimated size factor** (0–5 pts so longer tasks start earlier)
2. **Conflict-Free Allocation & Breaks**:
   - Preserves logged sessions (`completed`, `partial`, `skipped`) when regenerating.
   - Prevents overlapping `[start, end)` time intervals and enforces automatic breaks between consecutive blocks.
   - Interleaves subjects to prevent burnout and integrates due spaced revisions.
3. **Adaptive Scheduling** (`scheduler/adaptive.py`):
   - Marking a session `skipped` or `partial` can automatically reschedule unfinished minutes into the next available conflict-free slot with a boosted priority score.
   - Computes per-subject duration adjustment ratios (`sum(actual) / sum(planned)`, clamped between `0.75×` and `1.60×`) once ≥ 2 sessions are logged.
4. **Spaced Revision** (`scheduler/revision.py`):
   - Marking a topic completed automatically schedules revisions at configurable day intervals (initially **1, 3, and 7 days**).
5. **Future ML Readiness** (`scheduler/ml_interface.py`):
   - Duration estimation sits behind the `DurationEstimator` abstract class. No fake ML model or synthetic training data is used; `FutureMLDurationEstimator` cleanly raises `NotImplementedError` until real student logs exist.
