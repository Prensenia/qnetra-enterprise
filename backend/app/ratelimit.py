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
# Window length of each slot, so a full map can drop only slots that have expired.
_WINDOWS: dict[str, int] = {}

# Bound the map so an attacker rotating keys cannot grow process memory without
# limit. Only expired slots are evicted: dropping a live slot would reset the
# daily helper cap or another caller's bucket (N-01).
MAX_KEYS = 10000
CITIZEN_CASES_PER_HOUR = 5
EVIDENCE_UPLOADS_PER_HOUR = 10
AI_HELPER_PER_HOUR = 20
AI_HELPER_PER_DAY = 500


def _evict_expired(now: float) -> None:
    """Remove slots whose last hit is older than that slot's own window.

    Caller holds ``_LOCK``. A live bucket (for example the daily cap) is never
    removed, so a flood of fresh keys cannot reset a cap in force.
    """
    expired = [slot for slot, hits in _HITS.items() if not hits or now - hits[-1] >= _WINDOWS.get(slot, 3600)]
    for slot in expired:
        del _HITS[slot]
        _WINDOWS.pop(slot, None)


def allow(bucket: str, key: str, limit: int, window_seconds: int = 3600) -> bool:
    """Record a hit for ``bucket:key`` and say whether it is inside the limit.

    When the map is full of live slots a new key is refused (``False``) instead
    of evicting a slot that still has a cap in force; the caller answers 429.
    """
    now = time.monotonic()
    slot = f"{bucket}:{key}"
    with _LOCK:
        recent = [t for t in _HITS.get(slot, []) if now - t < window_seconds]
        if len(recent) >= limit:
            _HITS[slot] = recent
            _WINDOWS[slot] = window_seconds
            return False
        if slot not in _HITS and len(_HITS) >= MAX_KEYS:
            _evict_expired(now)
            if len(_HITS) >= MAX_KEYS:
                return False
        recent.append(now)
        _HITS[slot] = recent
        _WINDOWS[slot] = window_seconds
    return True


def retry_after(bucket: str, key: str, window_seconds: int = 3600) -> int:
    """Whole seconds until the oldest hit in the window falls out.

    A refused key with no stored hits means the map was full of live slots
    (N-01), so the honest wait is one full window, not zero.
    """
    now = time.monotonic()
    with _LOCK:
        hits = _HITS.get(f"{bucket}:{key}", [])
        if not hits:
            return int(window_seconds)
        return max(0, int(window_seconds - (now - hits[0])))


def reset() -> None:
    """Test hook: forget every window."""
    with _LOCK:
        _HITS.clear()
        _WINDOWS.clear()
