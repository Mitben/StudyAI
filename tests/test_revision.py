"""Tests for spaced revision planner."""

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from database.db import init_db
from database import repositories as repo
from scheduler.revision import parse_intervals, rebuild_pending_revisions, schedule_revisions_for_topic


class TestSpacedRevision(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "rev_test.db"
        init_db(self.db_path)
        repo.save_profile(
            {
                "name": "Dev",
                "academic_year": "3rd Year",
                "course": "CS",
                "revision_intervals": "1,3,7",
            },
            self.db_path,
        )
        self.subj = repo.create_subject({"name": "OS"}, self.db_path)
        self.topic = repo.create_topic(
            {"subject_id": self.subj["id"], "chapter": "Ch 1", "title": "Paging"},
            self.db_path,
        )

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_parse_intervals(self):
        self.assertEqual(parse_intervals("7, 1, 3, 3"), [1, 3, 7])
        self.assertEqual(parse_intervals("invalid"), [1, 3, 7])

    def test_schedule_and_rebuild_revisions(self):
        base = date.today()
        revs = schedule_revisions_for_topic(self.topic["id"], self.subj["id"], base_date=base, db_path=self.db_path)
        self.assertEqual(len(revs), 3)
        self.assertEqual([r["interval_days"] for r in revs], [1, 3, 7])
        self.assertEqual(revs[0]["scheduled_date"], (base + timedelta(days=1)).isoformat())

        # Mark topic completed and rebuild with custom intervals
        repo.update_topic(self.topic["id"], {"is_completed": 1}, self.db_path)
        created = rebuild_pending_revisions([2, 5], self.db_path)
        self.assertEqual(created, 2)
        updated = repo.list_revisions(status="pending", db_path=self.db_path)
        self.assertEqual([r["interval_days"] for r in updated], [2, 5])


if __name__ == "__main__":
    unittest.main()
