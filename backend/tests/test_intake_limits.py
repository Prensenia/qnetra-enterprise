"""The public intake endpoints are rate limited, per IP and per case.

The complaint endpoint needs no account, so it is the one route an anonymous
caller can use to write rows. These tests pin the 429 and the Retry-After header
for both buckets instead of trusting that the limiter is wired in.
"""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402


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
def fresh_windows():
    ratelimit.reset()
    yield
    ratelimit.reset()


def _complaint(name: str = "Limit Test") -> dict:
    return {
        "complainant_name": name,
        "mobile": "9000000001",
        "email": "limit.test@citizen.in",
        "city": "Chandigarh",
        "scam_type": "UPI fraud",
        "narrative": "rate limit fixture",
        "incident_time": "2026-12-10T10:00:00+05:30",
        "victim_bank": "SBI",
        "victim_upi": "limit@upi",
        "amount_inr": 100,
    }


def test_complaint_intake_is_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(ratelimit, "CITIZEN_CASES_PER_HOUR", 2)
    for _ in range(2):
        assert client.post("/api/v1/citizen/cases", json=_complaint()).status_code == 200

    blocked = client.post("/api/v1/citizen/cases", json=_complaint())
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After", "").isdigit()
    assert "1930" in blocked.json()["detail"]


def test_evidence_upload_is_limited_per_case(client, monkeypatch):
    monkeypatch.setattr(ratelimit, "EVIDENCE_UPLOADS_PER_HOUR", 2)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@cybernautics.in", "password": "Admin@123"},
    )
    if login.status_code != 200:
        pytest.skip(f"seed officer not available: {login.status_code}")
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # The citizen token is single-use by design, so the per-case limit is
    # exercised with the officer path, which shares the same bucket.
    payload = b"utr,amount\n420192830192,100\n"
    for _ in range(2):
        res = client.post(
            "/api/v1/citizen/cases/CYB-2026-089/evidence",
            headers=headers,
            files={"file": ("statement.csv", io.BytesIO(payload), "text/csv")},
            data={"client_sha256": hashlib.sha256(payload).hexdigest()},
        )
        assert res.status_code == 200, res.text

    blocked = client.post(
        "/api/v1/citizen/cases/CYB-2026-089/evidence",
        headers=headers,
        files={"file": ("statement.csv", io.BytesIO(payload), "text/csv")},
        data={"client_sha256": hashlib.sha256(payload).hexdigest()},
    )
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After", "").isdigit()
