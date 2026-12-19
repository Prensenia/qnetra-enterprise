"""P10-F01: login and public throttle maps stay bounded under rotating keys."""


def test_login_throttle_maps_are_bounded(monkeypatch):
    from app.routers import auth

    monkeypatch.setattr(auth, "MAX_THROTTLE_KEYS", 5)
    auth._FAILS.clear()
    auth._LAST_FAIL.clear()
    for index in range(30):
        auth._record_fail(f"email-{index}@example.invalid|203.0.113.1", f"password-{index}")
    assert len(auth._FAILS) <= 5
    assert len(auth._LAST_FAIL) <= 5
    auth._FAILS.clear()
    auth._LAST_FAIL.clear()


def test_public_ratelimit_map_is_bounded(monkeypatch):
    from app import ratelimit

    ratelimit.reset()
    monkeypatch.setattr(ratelimit, "MAX_KEYS", 5)
    for index in range(30):
        assert ratelimit.allow("bucket", f"key-{index}", 10) is True
    assert len(ratelimit._HITS) <= 5
    ratelimit.reset()
