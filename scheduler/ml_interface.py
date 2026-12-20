"""Future Machine Learning integration interface (no fake ML!).

This module separates duration estimation behind a clean Python interface.
Right now, StudySync uses `HistoricalRatioEstimator`, which is a transparent,
rule-based statistical adjustment derived purely from the student's real
`study_history` rows in SQLite.

When the team collects sufficient real student data later, a trained
scikit-learn / regression model can subclass `DurationEstimator` and be
swapped in without rewriting the scheduling engine.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional


class DurationEstimator(ABC):
    """Base contract for estimating realistic study duration in minutes."""

    @abstractmethod
    def estimate_minutes(
        self,
        base_minutes: int,
        subject_id: int,
        difficulty: int = 3,
        category: str = "general study",
    ) -> Dict[str, Any]:
        """Return adjusted minutes plus a human-readable explanation."""


class HistoricalRatioEstimator(DurationEstimator):
    """Transparent rule-based duration adjuster using real subject study history.

    Computes factor = sum(actual_minutes) / sum(estimated_minutes) for subjects
    with at least `min_samples` completed/partial sessions, clamped to safe bounds.
    """

    def __init__(
        self,
        subject_stats: Dict[int, Dict[str, Any]],
        min_samples: int = 2,
        min_factor: float = 0.75,
        max_factor: float = 1.60,
    ) -> None:
        self.subject_stats = subject_stats
        self.min_samples = min_samples
        self.min_factor = min_factor
        self.max_factor = max_factor

    def get_factor(self, subject_id: int) -> Dict[str, Any]:
        stats = self.subject_stats.get(subject_id)
        if not stats or stats["sample_count"] < self.min_samples or stats["total_estimated"] <= 0:
            return {
                "factor": 1.0,
                "sample_count": stats["sample_count"] if stats else 0,
                "applied": False,
                "reason": "Not enough completed history yet (minimum 2 sessions required).",
            }
        raw_ratio = stats["total_actual"] / stats["total_estimated"]
        clamped = max(self.min_factor, min(self.max_factor, raw_ratio))
        return {
            "factor": round(clamped, 2),
            "sample_count": stats["sample_count"],
            "avg_estimated": round(stats["total_estimated"] / stats["sample_count"], 1),
            "avg_actual": round(stats["total_actual"] / stats["sample_count"], 1),
            "applied": abs(clamped - 1.0) >= 0.05,
            "reason": (
                f"Adjusted by {clamped:.2f}x from {stats['sample_count']} logged session(s) "
                f"(avg {stats['total_actual'] / stats['sample_count']:.0f}m actual vs "
                f"{stats['total_estimated'] / stats['sample_count']:.0f}m planned)."
            ),
        }

    def estimate_minutes(
        self,
        base_minutes: int,
        subject_id: int,
        difficulty: int = 3,
        category: str = "general study",
    ) -> Dict[str, Any]:
        info = self.get_factor(subject_id)
        adjusted = int(round(base_minutes * info["factor"]))
        # Round up to nearest 5 minutes for neat timetable blocks (minimum 15 mins)
        adjusted = max(15, ((adjusted + 4) // 5) * 5)
        return {
            "base_minutes": base_minutes,
            "adjusted_minutes": adjusted,
            "factor": info["factor"],
            "applied": info["applied"],
            "reason": info["reason"],
            "model_type": "rule_based_history_ratio",
        }


class FutureMLDurationEstimator(DurationEstimator):
    """Placeholder architecture for a future trained ML model.

    Intentionally NOT activated until genuine training data is collected and
    validated. Calling `estimate_minutes` raises NotImplementedError so the
    application never fakes AI predictions.
    """

    def __init__(self, model_path: Optional[str] = None) -> None:
        self.model_path = model_path

    def estimate_minutes(
        self,
        base_minutes: int,
        subject_id: int,
        difficulty: int = 3,
        category: str = "general study",
    ) -> Dict[str, Any]:
        raise NotImplementedError(
            "No ML model is trained yet. Use HistoricalRatioEstimator until sufficient "
            "student study logs exist to train and validate a regression model."
        )
