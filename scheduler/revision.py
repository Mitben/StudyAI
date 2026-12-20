"""Spaced revision scheduling module.

Automatically generates follow-up revision entries after a topic is marked
completed, using configurable day intervals (default: 1, 3, and 7 days).
"""

from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional

from config import DEFAULT_REVISION_INTERVALS
from database import repositories as repo


def parse_intervals(raw_value: Optional[str]) -> List[int]:
    """Parse a comma-separated string like '1,3,7' into sorted positive integers."""
    if not raw_value:
        return list(DEFAULT_REVISION_INTERVALS)
    parsed = []
    for part in str(raw_value).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            days = int(part)
            if 1 <= days <= 180 and days not in parsed:
                parsed.append(days)
        except ValueError:
            continue
    return sorted(parsed) if parsed else list(DEFAULT_REVISION_INTERVALS)


def get_configured_intervals(db_path: Optional[Path] = None) -> List[int]:
    """Fetch the student's configured revision intervals from SQLite."""
    profile = repo.get_profile(db_path)
    if not profile:
        return list(DEFAULT_REVISION_INTERVALS)
    return parse_intervals(profile.get("revision_intervals"))


def schedule_revisions_for_topic(
    topic_id: int,
    subject_id: int,
    intervals: Optional[List[int]] = None,
    base_date: Optional[date] = None,
    db_path: Optional[Path] = None,
) -> List[dict]:
    """Create spaced revision rows for a completed topic (clearing old pending ones first)."""
    active_intervals = intervals if intervals else get_configured_intervals(db_path)
    anchor = base_date if base_date else date.today()

    # Replace any pending revisions for the same topic to avoid duplicates
    repo.delete_pending_revisions_for_topic(topic_id, db_path)

    created = []
    for idx, days in enumerate(active_intervals, start=1):
        target_date = (anchor + timedelta(days=days)).isoformat()
        rev = repo.create_revision(
            topic_id=topic_id,
            subject_id=subject_id,
            revision_number=idx,
            interval_days=days,
            scheduled_date=target_date,
            db_path=db_path,
        )
        created.append(rev)
    return created


def rebuild_pending_revisions(intervals: List[int], db_path: Optional[Path] = None) -> int:
    """Regenerate pending spaced revisions for all completed topics using new intervals."""
    topics = repo.list_topics(db_path=db_path)
    total_created = 0
    for topic in topics:
        if topic["is_completed"] == 1:
            # Use original completion date if available, otherwise today
            base = date.today()
            if topic.get("completed_at"):
                try:
                    base = date.fromisoformat(topic["completed_at"][:10])
                except ValueError:
                    base = date.today()
            revs = schedule_revisions_for_topic(
                topic["id"],
                topic["subject_id"],
                intervals=intervals,
                base_date=base,
                db_path=db_path,
            )
            total_created += len(revs)
    return total_created
