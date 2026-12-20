"""Tests for SQLite schema, relationships, persistence, and CRUD."""

import tempfile
import unittest
from pathlib import Path

from database.db import init_db
from database import repositories as repo


class TestDatabaseLayer(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test.db"
        init_db(self.db_path)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_profile_persists_across_connections(self):
        repo.save_profile(
            {
                "name": "Priya Patel",
                "academic_year": "2nd Year",
                "course": "B.Sc Computer Science",
                "daily_study_hours": 3.5,
                "preferred_start_time": "08:30",
                "preferred_end_time": "19:30",
                "revision_intervals": "1,4,10",
            },
            self.db_path,
        )
        loaded = repo.get_profile(self.db_path)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["name"], "Priya Patel")
        self.assertEqual(loaded["daily_study_hours"], 3.5)
        self.assertEqual(loaded["revision_intervals"], "1,4,10")

    def test_subject_topic_cascade_and_completion_pct(self):
        subj = repo.create_subject({"name": "Algorithms", "code": "CS201"}, self.db_path)
        t1 = repo.create_topic({"subject_id": subj["id"], "chapter": "Ch 1", "title": "Sorting"}, self.db_path)
        repo.create_topic({"subject_id": subj["id"], "chapter": "Ch 1", "title": "Searching"}, self.db_path)

        repo.update_topic(t1["id"], {"is_completed": 1}, self.db_path)
        subjects = repo.list_subjects(self.db_path)
        self.assertEqual(len(subjects), 1)
        self.assertEqual(subjects[0]["completion_pct"], 50.0)

        # Deleting subject cascades to its topics
        self.assertTrue(repo.delete_subject(subj["id"], self.db_path))
        self.assertEqual(repo.list_topics(db_path=self.db_path), [])


if __name__ == "__main__":
    unittest.main()
