"""Tests for per-visitor demo isolation, engineering curriculum, security & env separation."""

import tempfile
import unittest
from pathlib import Path

from app import create_app
from security import SlidingWindowRateLimiter, is_valid_hex_color, is_valid_workspace_id


EXPECTED_ENGINEERING_SUBJECTS = {
    "Engineering Mathematics",
    "Engineering Chemistry",
    "Introduction to CSE",
    "Kannada Kali",
    "Design Thinking",
    "Engineering Graphics",
}


class TestDemoIsolationAndEnvironments(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.base = Path(self.tmpdir.name)
        self.demo_app = create_app(
            app_mode="demo",
            demo_template_db=self.base / "demo_template.db",
            demo_workspaces_dir=self.base / "demo_workspaces",
            allow_blank_preview=False,
            seed_if_empty=True,
        )
        self.demo_app.config["TESTING"] = True
        self.demo_app.config["SESSION_COOKIE_SECURE"] = False

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_engineering_demo_curriculum_present(self):
        client = self.demo_app.test_client()
        subjects = client.get("/api/subjects").get_json()["data"]
        names = {s["name"] for s in subjects}
        self.assertEqual(names, EXPECTED_ENGINEERING_SUBJECTS)

    def test_visitors_have_completely_isolated_demo_workspaces(self):
        visitor_a = self.demo_app.test_client()
        visitor_b = self.demo_app.test_client()

        # Both visitors start with the exact 6 engineering subjects
        self.assertEqual(len(visitor_a.get("/api/subjects").get_json()["data"]), 6)
        self.assertEqual(len(visitor_b.get("/api/subjects").get_json()["data"]), 6)

        # Visitor A adds a custom subject
        res_a = visitor_a.post(
            "/api/subjects",
            json={"name": "Visitor A Robotics", "code": "RO101", "color": "#1E3A5F"},
        )
        self.assertEqual(res_a.status_code, 201)

        # Visitor A sees 7 subjects; Visitor B MUST still see only 6!
        names_a = {s["name"] for s in visitor_a.get("/api/subjects").get_json()["data"]}
        names_b = {s["name"] for s in visitor_b.get("/api/subjects").get_json()["data"]}
        self.assertIn("Visitor A Robotics", names_a)
        self.assertEqual(len(names_a), 7)
        self.assertEqual(names_b, EXPECTED_ENGINEERING_SUBJECTS)

        # Visitor B adds their own custom subject
        res_b = visitor_b.post(
            "/api/subjects",
            json={"name": "Visitor B AI Lab", "code": "AI101", "color": "#6C5CE7"},
        )
        self.assertEqual(res_b.status_code, 201)

        # Resetting Visitor A restores ONLY Visitor A and leaves Visitor B untouched
        reset_res = visitor_a.post("/api/demo/reset")
        self.assertEqual(reset_res.status_code, 200)

        names_a_after = {s["name"] for s in visitor_a.get("/api/subjects").get_json()["data"]}
        names_b_after = {s["name"] for s in visitor_b.get("/api/subjects").get_json()["data"]}
        self.assertEqual(names_a_after, EXPECTED_ENGINEERING_SUBJECTS)
        self.assertIn("Visitor B AI Lab", names_b_after)

    def test_public_demo_hides_shared_blank_preview_and_validates_inputs(self):
        client = self.demo_app.test_client()
        self.assertEqual(client.get("/blank").status_code, 404)
        self.assertEqual(client.get("/blank/reset").status_code, 404)

        # Invalid hex color rejected
        bad_color = client.post("/api/subjects", json={"name": "Bad Color", "color": "javascript:alert(1)"})
        self.assertEqual(bad_color.status_code, 400)

        # Oversized text rejected
        too_long = client.post("/api/subjects", json={"name": "X" * 200})
        self.assertEqual(too_long.status_code, 400)

        # Security headers are present
        home = client.get("/")
        self.assertEqual(home.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(home.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(home.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")

        # Footer uses visitor-scoped reset label, no admin/global leaks
        html = home.get_data(as_text=True)
        self.assertIn("Reset My Demo", html)
        self.assertNotIn("Preview Blank View", html)

    def test_production_mode_is_blank_and_strictly_separate(self):
        prod_app = create_app(
            app_mode="production",
            db_path=self.base / "production.db",
            seed_if_empty=True,
        )
        prod_app.config["TESTING"] = True
        prod_app.config["SESSION_COOKIE_SECURE"] = False
        client = prod_app.test_client()

        # Production starts completely blank with zero demo data
        dash = client.get("/api/dashboard").get_json()["data"]
        self.assertIsNone(dash["profile"])
        self.assertEqual(dash["subjects"], [])
        self.assertEqual(dash["pending_tasks_count"], 0)
        self.assertEqual(dash["today_sessions"], [])

        # All demo routes are disabled in production
        self.assertEqual(client.post("/api/demo/reset").status_code, 404)
        self.assertEqual(client.get("/demo").status_code, 404)
        self.assertEqual(client.get("/blank").status_code, 404)

        # Demo UI controls are hidden in production
        html = client.get("/").get_data(as_text=True)
        self.assertNotIn("Reset My Demo", html)

    def test_security_helpers(self):
        self.assertTrue(is_valid_workspace_id("a" * 32))
        self.assertFalse(is_valid_workspace_id("../etc/passwd"))
        self.assertFalse(is_valid_workspace_id("short"))
        self.assertTrue(is_valid_hex_color("#6C5CE7"))
        self.assertFalse(is_valid_hex_color("red; background:url(x)"))

        limiter = SlidingWindowRateLimiter()
        self.assertTrue(limiter.allow("ip1", 2, 60)[0])
        self.assertTrue(limiter.allow("ip1", 2, 60)[0])
        self.assertFalse(limiter.allow("ip1", 2, 60)[0])


if __name__ == "__main__":
    unittest.main()
