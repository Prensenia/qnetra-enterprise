"""P10-F01 / N-01: throttle maps stay bounded, and a key flood cannot drop a live cap or lockout."""

import pytest
from fastapi import HTTPException


def test_login_throttle_maps_are_bounded(monkeypatch):
    from app.routers import auth

    monkeypatch.setattr(auth, "MAX_THROTTLE_KEYS", 5)
    auth._FAILS.clear()
    auth._LAST_FAIL.clear()
    for index in range(30):
        try:
            auth._record_fail(f"email-{index}@example.invalid|203.0.113.1", f"password-{index}")
        except HTTPException as exc:
            assert exc.status_code == 429
    assert len(auth._FAILS) <= 5
    assert len(auth._LAST_FAIL) <= 5
    auth._FAILS.clear()
    auth._LAST_FAIL.clear()


def test_public_ratelimit_map_is_bounded(monkeypatch):
    from app import ratelimit

    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "MAX_KEYS", 5)
    accepted = [ratelimit.allow("bucket", f"key-{index}", 10) for index in range(30)]
    # Once every slot is live the map refuses new keys instead of evicting one.
    assert accepted[:5] == [True] * 5
    assert not any(accepted[5:])
    assert len(ratelimit._HITS) <= 5
    # A refused new key still gets a real wait time, not Retry-After: 0.
    assert ratelimit.retry_after("bucket", "key-29", 3600) == 3600
    ratelimit.reset()


def test_daily_cap_survives_a_key_flood(monkeypatch):
    """N-01: flooding distinct IP keys must not reset the process-wide daily bucket."""
    from app import ratelimit

    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "MAX_KEYS", 10)
    assert ratelimit.allow("ai_helper_day", "all", 2, 86400) is True
    assert ratelimit.allow("ai_helper_day", "all", 2, 86400) is True
    assert ratelimit.allow("ai_helper_day", "all", 2, 86400) is False
    for index in range(50):
        ratelimit.allow("ai_helper_ip", f"198.51.100.{index}", 20)
    assert "ai_helper_day:all" in ratelimit._HITS
    # The third request is still refused: the daily cap was not dropped or reset.
    assert ratelimit.allow("ai_helper_day", "all", 2, 86400) is False
    ratelimit.reset()


def test_login_lockout_survives_a_key_flood(monkeypatch):
    """N-01: flooding distinct emails must not drop an active login lockout."""
    from app.routers import auth

    monkeypatch.setattr(auth, "MAX_THROTTLE_KEYS", 10)
    auth._FAILS.clear()
    auth._LAST_FAIL.clear()
    locked = "victim@example.invalid|203.0.113.9"
    for index in range(auth._MAX_FAILS):
        auth._record_fail(locked, f"wrong-password-{index}")
    with pytest.raises(HTTPException) as exc:
        auth._check_throttle(locked)
    assert exc.value.status_code == 429
    for index in range(50):
        try:
            auth._record_fail(f"flood-{index}@example.invalid|203.0.113.9", f"wrong-password-{index}")
        except HTTPException:
            pass
    assert locked in auth._FAILS
    with pytest.raises(HTTPException) as exc:
        auth._check_throttle(locked)
    assert exc.value.status_code == 429
    auth._FAILS.clear()
    auth._LAST_FAIL.clear()


def test_expired_slots_are_evicted_for_new_keys(monkeypatch):
    """N-01: once a slot's window has passed, a new key can take its place."""
    from app import ratelimit

    clock = [1000.0]
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: clock[0])
    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "MAX_KEYS", 2)
    assert ratelimit.allow("bucket", "old-1", 5, 60) is True
    assert ratelimit.allow("bucket", "old-2", 5, 60) is True
    # Both slots are live, so a third key is refused.
    assert ratelimit.allow("bucket", "new-1", 5, 60) is False
    clock[0] += 61
    # After the window, the expired slots go and the new key is accepted.
    assert ratelimit.allow("bucket", "new-1", 5, 60) is True
    assert "bucket:new-1" in ratelimit._HITS
    ratelimit.reset()
