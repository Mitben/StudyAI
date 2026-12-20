"""End-to-end Flask test client tests for pages and REST API routes."""

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from app import create_app


class TestStudySyncApp(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "app_test.db"
        self.app = create_app(
            app_mode="demo",
            db_path=self.db_path,
            allow_blank_preview=True,
            seed_if_empty=True,
        )
        self.app.config["TESTING"] = True
        self.app.config["SESSION_COOKIE_SECURE"] = False
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_all_pages_return_200(self):
        for route in ["/", "/profile", "/subjects", "/tasks", "/scheduler", "/progress", "/revisions", "/analytics"]:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} failed")

    def test_dashboard_and_analytics_return_real_data(self):
        dash = self.client.get("/api/dashboard").get_json()
        self.assertTrue(dash["ok"])
        self.assertGreater(dash["data"]["pending_tasks_count"], 0)
        self.assertEqual(dash["data"]["profile"]["name"], "Demo Student")

        an = self.client.get("/api/analytics").get_json()
        self.assertTrue(an["ok"])
        self.assertEqual(len(an["data"]["trends_14d"]["labels"]), 14)

    def test_task_validation_and_crud_cycle(self):
        # Missing fields should return 400 with helpful error
        bad = self.client.post("/api/tasks", json={"title": ""})
        self.assertEqual(bad.status_code, 400)
        self.assertFalse(bad.get_json()["ok"])

        subjects = self.client.get("/api/subjects").get_json()["data"]
        subj_id = subjects[0]["id"]

        created = self.client.post(
            "/api/tasks",
            json={
                "title": "Integration Test Task",
                "subject_id": subj_id,
                "category": "assignment",
                "deadline": (date.today() + timedelta(days=2)).isoformat(),
                "estimated_minutes": 60,
                "difficulty": 4,
                "priority": "high",
            },
        )
        self.assertEqual(created.status_code, 201)
        task_id = created.get_json()["data"]["id"]

        # Regenerate schedule and confirm task appears
        gen = self.client.post("/api/schedule/generate", json={"days": 7}).get_json()
        self.assertTrue(gen["ok"])
        self.assertGreater(gen["data"]["sessions_created"], 0)

        # Delete task cleanly
        deleted = self.client.delete(f"/api/tasks/{task_id}")
        self.assertEqual(deleted.status_code, 200)

    def test_completing_topic_schedules_spaced_revisions(self):
        topics = self.client.get("/api/topics").get_json()["data"]
        incomplete = next(t for t in topics if t["is_completed"] == 0)

        resp = self.client.put(f"/api/topics/{incomplete['id']}", json={"is_completed": 1})
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(len(data["revisions_scheduled"]), 3)

    def test_demo_reset_endpoint(self):
        resp = self.client.post("/api/demo/reset")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.get_json()["ok"])

    def test_blank_first_time_workspace_isolated_from_demo(self):
        # Enter blank first-time student view
        resp = self.client.get("/blank")
        self.assertEqual(resp.status_code, 200)

        # Verify genuinely empty SQLite state
        dash = self.client.get("/api/dashboard").get_json()["data"]
        self.assertIsNone(dash["profile"])
        self.assertEqual(dash["subjects"], [])
        self.assertEqual(dash["today_sessions"], [])
        self.assertEqual(dash["pending_tasks_count"], 0)
        self.assertEqual(dash["completed_tasks_count"], 0)
        self.assertEqual(dash["upcoming_deadlines"], [])
        self.assertEqual(dash["total_topics"], 0)
        self.assertEqual(dash["weekly_actual_hours"], 0.0)
        self.assertEqual(dash["weekly_planned_hours"], 0.0)

        # Adding a subject in blank mode persists to fresh DB
        created = self.client.post("/api/subjects", json={"name": "Fresh Biology", "code": "BIO101"})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(len(self.client.get("/api/subjects").get_json()["data"]), 1)

        # Switching to demo preserves all original engineering demo data untouched
        demo_resp = self.client.get("/demo", follow_redirects=True)
        self.assertEqual(demo_resp.status_code, 200)
        demo_dash = self.client.get("/api/dashboard").get_json()["data"]
        self.assertEqual(demo_dash["profile"]["name"], "Demo Student")
        self.assertEqual(len(demo_dash["subjects"]), 6)
        self.assertNotIn("Fresh Biology", [s["name"] for s in demo_dash["subjects"]])

        # Resetting blank workspace clears only fresh DB
        reset_blank = self.client.get("/blank/reset", follow_redirects=True)
        self.assertEqual(reset_blank.status_code, 200)
        self.assertEqual(self.client.get("/api/subjects").get_json()["data"], [])

        # Demo DB is still completely intact
        self.client.get("/demo")
        self.assertEqual(len(self.client.get("/api/subjects").get_json()["data"]), 6)


if __name__ == "__main__":
    unittest.main()
