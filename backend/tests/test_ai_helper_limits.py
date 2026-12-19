"""P11-F01: the anonymous citizen ai-helper is per-IP and daily rate limited."""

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
def _fresh_limits():
    from app import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()


def test_ai_helper_has_a_per_ip_limit(client, monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(ratelimit, "AI_HELPER_PER_HOUR", 1)
    first = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert first.status_code == 200, first.text
    second = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert second.status_code == 429, second.text
    assert second.headers["Retry-After"].isdigit()


def test_ai_helper_has_a_daily_cap(client, monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(ratelimit, "AI_HELPER_PER_HOUR", 100)
    monkeypatch.setattr(ratelimit, "AI_HELPER_PER_DAY", 1)
    first = client.post("/api/v1/citizen/ai-helper", json={"message": "help me"})
    assert first.status_code == 200, first.text
    second = client.post("/api/v1/citizen/ai-helper", json={"message": "help me"})
    assert second.status_code == 429, second.text
    assert "daily" in second.json()["detail"].lower()
