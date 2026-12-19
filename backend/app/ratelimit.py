"""Small fixed-window rate limiter for the public citizen endpoints.

A victim must be able to file without an account, so the endpoint cannot require
a token. It still must not be a free write amplifier: one IP can file five
complaints an hour, and one case accepts ten evidence uploads an hour.

This is per process, which is correct for the single-machine pilot and is stated
as a limit in docs/PROJECT_STATE.md. ``fly.toml`` keeps one machine.
"""

import threading
import time
from collections import defaultdict
from typing import DefaultDict

_LOCK = threading.Lock()
_HITS: DefaultDict[str, list[float]] = defaultdict(list)

# Bound the map so an attacker rotating keys cannot grow process memory without
# limit. Oldest-inserted slots are evicted first, which is enough for a pilot.
MAX_KEYS = 10000
CITIZEN_CASES_PER_HOUR = 5
EVIDENCE_UPLOADS_PER_HOUR = 10
AI_HELPER_PER_HOUR = 20
AI_HELPER_PER_DAY = 500


def allow(bucket: str, key: str, limit: int, window_seconds: int = 3600) -> bool:
    """Record a hit for ``bucket:key`` and say whether it is inside the limit."""
    now = time.monotonic()
    slot = f"{bucket}:{key}"
    with _LOCK:
        if slot not in _HITS and len(_HITS) >= MAX_KEYS:
            while len(_HITS) >= MAX_KEYS:
                _HITS.pop(next(iter(_HITS)))
        recent = [t for t in _HITS[slot] if now - t < window_seconds]
        if len(recent) >= limit:
            _HITS[slot] = recent
            return False
        recent.append(now)
        _HITS[slot] = recent
    return True


def retry_after(bucket: str, key: str, window_seconds: int = 3600) -> int:
    """Whole seconds until the oldest hit in the window falls out."""
    now = time.monotonic()
    with _LOCK:
        hits = _HITS.get(f"{bucket}:{key}", [])
        if not hits:
            return 0
        return max(0, int(window_seconds - (now - hits[0])))


def reset() -> None:
    """Test hook: forget every window."""
    with _LOCK:
        _HITS.clear()
