"""One login attempt spends one failed-attempt chance (F-07).

The login page calls /api/auth/login and then /api/v1/auth/login for the same
click. Before the fix, three clicks wrote six failures and locked the account.
"""

import uuid

import pytest

pytest.importorskip("httpx")


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _clear_throttle():
    from app.routers import auth as auth_router

    auth_router._FAILS.clear()
    auth_router._LAST_FAIL.clear()
    yield
    auth_router._FAILS.clear()
    auth_router._LAST_FAIL.clear()


def _attempt(client, email: str, password: str) -> int:
    # Both calls a real click makes, in the order the page makes them.
    first = client.post("/api/auth/login", json={"email": email, "password": password})
    second = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert first.status_code == second.status_code, (first.text, second.text)
    return int(second.status_code)


def test_three_wrong_attempts_do_not_lock_the_account(client):
    email = f"lockout.three.{uuid.uuid4().hex[:8]}@example.invalid"
    for _ in range(3):
        assert _attempt(client, email, "wrong-password") == 401


def test_the_sixth_failed_attempt_is_refused_with_a_retry_time(client):
    email = f"lockout.six.{uuid.uuid4().hex[:8]}@example.invalid"
    # A different password each time: these are six separate guesses, not one
    # click retried, so each must be counted.
    for index in range(5):
        res = client.post("/api/v1/auth/login", json={"email": email, "password": f"wrong-password-{index}"})
        assert res.status_code == 401, res.text

    blocked = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password-x"})
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"].isdigit()
    assert "Try again in" in blocked.json()["detail"]
    # Both paths share one bucket, so the legacy alias is locked too.
    legacy = client.post("/api/auth/login", json={"email": email, "password": "wrong-password-x"})
    assert legacy.status_code == 429
