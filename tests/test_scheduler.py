"""Tests for rule-based scheduling, non-overlapping slots, and adaptive logic."""

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from database.db import init_db
from database import repositories as repo
from scheduler.adaptive import reschedule_unfinished_session
from scheduler.engine import (
    compute_task_priority_score,
    generate_weekly_schedule,
    intervals_overlap,
    time_to_minutes,
)
from scheduler.ml_interface import FutureMLDurationEstimator


class TestSchedulerEngine(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "sched_test.db"
        init_db(self.db_path)

        repo.save_profile(
            {
                "name": "Test Student",
                "academic_year": "3rd Year",
                "course": "CS",
                "daily_study_hours": 3.0,
                "preferred_start_time": "09:00",
                "preferred_end_time": "18:00",
                "session_duration_minutes": 50,
                "break_duration_minutes": 10,
                "difficulty_areas": "Graphs",
                "revision_intervals": "1,3,7",
            },
            self.db_path,
        )
        self.subj = repo.create_subject({"name": "Graph Theory", "code": "CS310"}, self.db_path)
        self.subj2 = repo.create_subject({"name": "Ethics", "code": "HU101"}, self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_urgent_hard_task_scores_higher(self):
        today = date.today()
        urgent = {
            "title": "Graphs Midterm",
            "subject_name": "Graph Theory",
            "deadline": (today + timedelta(days=1)).isoformat(),
            "priority": "critical",
            "difficulty": 5,
            "category": "examination",
            "estimated_minutes": 120,
            "missed_count": 0,
        }
        easy = {
            "title": "Reading Notes",
            "subject_name": "Ethics",
            "deadline": (today + timedelta(days=12)).isoformat(),
            "priority": "low",
            "difficulty": 1,
            "category": "general study",
            "estimated_minutes": 40,
            "missed_count": 0,
        }
        s1, reason1 = compute_task_priority_score(urgent, today, difficulty_areas="Graphs")
        s2, _ = compute_task_priority_score(easy, today, difficulty_areas="Graphs")
        self.assertGreater(s1, s2)
        self.assertIn("Focus area", reason1)

    def test_generated_schedule_has_no_overlaps_and_respects_breaks(self):
        today = date.today()
        repo.create_task(
            {
                "title": "Task A",
                "subject_id": self.subj["id"],
                "category": "examination",
                "deadline": (today + timedelta(days=2)).isoformat(),
                "estimated_minutes": 180,
                "difficulty": 5,
                "priority": "critical",
            },
            self.db_path,
        )
        repo.create_task(
            {
                "title": "Task B",
                "subject_id": self.subj2["id"],
                "category": "assignment",
                "deadline": (today + timedelta(days=3)).isoformat(),
                "estimated_minutes": 120,
                "difficulty": 3,
                "priority": "high",
            },
            self.db_path,
        )

        result = generate_weekly_schedule(start_date=today, days=7, db_path=self.db_path)
        self.assertGreater(result["sessions_created"], 0)

        # Group sessions by day and verify NO overlap and >= 10 min break gap
        by_day = {}
        for s in result["sessions"]:
            by_day.setdefault(s["session_date"], []).append(s)

        for d_str, day_sessions in by_day.items():
            ordered = sorted(day_sessions, key=lambda x: time_to_minutes(x["start_time"]))
            for i in range(len(ordered) - 1):
                a_start = time_to_minutes(ordered[i]["start_time"])
                a_end = time_to_minutes(ordered[i]["end_time"])
                b_start = time_to_minutes(ordered[i + 1]["start_time"])
                b_end = time_to_minutes(ordered[i + 1]["end_time"])
                self.assertFalse(intervals_overlap(a_start, a_end, b_start, b_end), f"Overlap on {d_str}")
                self.assertGreaterEqual(b_start - a_end, 10, f"Missing break on {d_str}")

    def test_adaptive_rescheduling_boosts_priority_and_avoids_overlap(self):
        today = date.today()
        task = repo.create_task(
            {
                "title": "Graphs Practice",
                "subject_id": self.subj["id"],
                "category": "assignment",
                "deadline": (today + timedelta(days=3)).isoformat(),
                "estimated_minutes": 60,
                "difficulty": 4,
                "priority": "high",
            },
            self.db_path,
        )
        sess = repo.create_session(
            {
                "task_id": task["id"],
                "subject_id": self.subj["id"],
                "title": task["title"],
                "session_date": today.isoformat(),
                "start_time": "09:00",
                "end_time": "09:50",
                "planned_minutes": 50,
                "status": "scheduled",
                "priority_score": 40.0,
            },
            self.db_path,
        )
        repo.update_session_status(sess["id"], "skipped", actual_minutes=0, db_path=self.db_path)

        outcome = reschedule_unfinished_session(sess["id"], db_path=self.db_path)
        self.assertTrue(outcome["rescheduled"])
        updated_task = repo.get_task(task["id"], self.db_path)
        self.assertEqual(updated_task["missed_count"], 1)
        new_s = outcome["new_session"]
        self.assertEqual(new_s["session_type"], "adaptive_reschedule")
        self.assertGreater(new_s["priority_score"], 40.0)

        # Ensure new session doesn't overlap the original 09:00-09:50 slot on same day
        if new_s["session_date"] == today.isoformat():
            self.assertFalse(
                intervals_overlap(
                    time_to_minutes("09:00"),
                    time_to_minutes("09:50"),
                    time_to_minutes(new_s["start_time"]),
                    time_to_minutes(new_s["end_time"]),
                )
            )

    def test_historical_duration_adjustment(self):
        # Log two completed sessions that consistently took 1.3x longer than planned
        for offset in (-2, -1):
            d = (date.today() + timedelta(days=offset)).isoformat()
            s = repo.create_session(
                {
                    "subject_id": self.subj["id"],
                    "title": "Study Block",
                    "session_date": d,
                    "start_time": "09:00",
                    "end_time": "09:50",
                    "planned_minutes": 50,
                    "status": "scheduled",
                },
                self.db_path,
            )
            repo.update_session_status(s["id"], "completed", actual_minutes=65, db_path=self.db_path)

        repo.create_task(
            {
                "title": "Long Graph Task",
                "subject_id": self.subj["id"],
                "category": "general study",
                "deadline": (date.today() + timedelta(days=4)).isoformat(),
                "estimated_minutes": 50,
                "difficulty": 4,
                "priority": "medium",
            },
            self.db_path,
        )
        result = generate_weekly_schedule(start_date=date.today(), days=7, db_path=self.db_path)
        adj = result["duration_adjustments"][self.subj["id"]]
        self.assertEqual(adj["factor"], 1.3)
        self.assertTrue(adj["applied"])

    def test_ml_placeholder_never_fakes_predictions(self):
        ml = FutureMLDurationEstimator()
        with self.assertRaises(NotImplementedError):
            ml.estimate_minutes(60, subject_id=1)


if __name__ == "__main__":
    unittest.main()
