"""Lightweight security, validation, and abuse-protection helpers for StudySync.

Uses only Python's standard library so the project stays beginner-friendly
and requires no extra packages for safe public demo hosting.
"""

from collections import defaultdict, deque
import re
import time
from typing import Deque, Dict, Optional, Tuple

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
WORKSPACE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def is_valid_workspace_id(value: Optional[str]) -> bool:
    """Strictly verify a workspace ID is a 32-char lowercase hex UUID."""
    return bool(value and WORKSPACE_ID_RE.match(value))


def sanitize_text(value: object, max_length: int) -> str:
    """Trim whitespace and cap string length to prevent oversized payloads."""
    text = str(value if value is not None else "").strip()
    if len(text) > max_length:
        return text[:max_length]
    return text


def is_valid_hex_color(value: Optional[str]) -> bool:
    """Validate CSS hex color strings like '#6C5CE7'."""
    return bool(value and HEX_COLOR_RE.match(str(value).strip()))


def validate_length(value: object, field_label: str, max_length: int, required: bool = False) -> Optional[str]:
    """Return a clear error message if text violates required/length constraints."""
    text = str(value if value is not None else "").strip()
    if required and not text:
        return f"{field_label} is required."
    if len(text) > max_length:
        return f"{field_label} must be {max_length} characters or fewer."
    return None


class SlidingWindowRateLimiter:
    """Simple per-IP in-memory sliding-window rate limiter.

    Suitable for single-instance Draft/Demo hosting to prevent accidental or
    malicious request flooding (e.g., repeatedly resetting demo workspaces).
    """

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str, max_requests: int, window_seconds: int) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = self._hits[key]

        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
            return False, retry_after

        bucket.append(now)

        # Prevent unbounded memory growth if many distinct IPs visit
        if len(self._hits) > 2000:
            stale_keys = [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]
            for k in stale_keys:
                self._hits.pop(k, None)

        return True, 0


def apply_security_headers(response):
    """Attach baseline defensive HTTP security headers to every response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response
