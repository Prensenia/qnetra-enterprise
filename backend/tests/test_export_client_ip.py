"""P16-F01: the Section 63 export audit row uses the resolved client IP."""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

EVIDENCE = b"utr,amount\n420192830195,100\n"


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


@pytest.fixture(scope="module")
def officer_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def test_export_audit_row_uses_the_resolved_client_ip(client, officer_token, monkeypatch):
    from sqlalchemy import text

    from app.db import SessionLocal
    from app.routers import reporting

    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Client IP Fixture",
            "mobile": "9000000005",
            "email": "clientip.fixture@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "client ip fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "clientip@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    case_id = body["case_id"]
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={"client_sha256": hashlib.sha256(EVIDENCE).hexdigest(), "upload_token": body["upload_token"]},
    )
    assert uploaded.status_code == 200, uploaded.text
    monkeypatch.setattr(reporting, "resolve_client_ip", lambda request: "203.0.113.7")
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id},
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert res.status_code == 200, res.text
    with SessionLocal() as db:
        row = db.execute(
            text("SELECT client_ip FROM audit_logs " "WHERE case_id = :cid AND action = 'EXPORT_PDF' ORDER BY timestamp_utc DESC LIMIT 1"),
            {"cid": case_id},
        ).first()
    assert row is not None and row[0] == "203.0.113.7"
