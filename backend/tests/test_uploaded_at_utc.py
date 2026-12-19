"""P17-F03: evidence rows carry uploaded_at_utc and keep uploaded_at_ist."""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

UPLOAD = b"utr,amount\n420192830196,250\n"
INGEST_CSV = b"source_id,target_id,amount,asset,timestamp,utr\nTSRC,TTGT,250,INR,2026-12-10T10:00:00+05:30,420192830197\n"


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
def admin_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def _file_case(client, email: str, name: str) -> dict:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": name,
            "mobile": "9000000007",
            "email": email,
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "uploaded at fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "uploaded@upi",
            "amount_inr": 250,
        },
    )
    assert created.status_code == 200, created.text
    return created.json()


def test_upload_and_ingest_write_uploaded_at_utc(client, admin_token):
    from app.db import SessionLocal
    from app.models import EvidenceFile

    body = _file_case(client, "uploaded.utc@citizen.in", "UTC Upload Fixture")
    uploaded = client.post(
        f"/api/v1/citizen/cases/{body['case_id']}/evidence",
        files={"file": ("utc.csv", io.BytesIO(UPLOAD), "text/csv")},
        data={"client_sha256": hashlib.sha256(UPLOAD).hexdigest(), "upload_token": body["upload_token"]},
    )
    assert uploaded.status_code == 200, uploaded.text
    with SessionLocal() as db:
        row = db.query(EvidenceFile).filter(EvidenceFile.case_id == body["case_id"]).one()
        assert row.uploaded_at_utc
        assert row.uploaded_at_utc == row.uploaded_at_ist
        assert row.uploaded_at_utc.endswith("Z")

    ingest_body = _file_case(client, "ingest.utc@citizen.in", "UTC Ingest Fixture")
    ingested = client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("utc-ingest.csv", io.BytesIO(INGEST_CSV), "text/csv")},
        data={"case_id": ingest_body["case_id"], "client_sha256": hashlib.sha256(INGEST_CSV).hexdigest()},
    )
    assert ingested.status_code == 200, ingested.text
    with SessionLocal() as db:
        row = db.query(EvidenceFile).filter(EvidenceFile.case_id == ingest_body["case_id"]).one()
        assert row.uploaded_at_utc
        assert row.uploaded_at_utc == row.uploaded_at_ist
