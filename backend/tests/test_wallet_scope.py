"""P03-F01: wallet routes apply the case scope rule and return 200 empty with no case."""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

WALLET = f"WALLET_{uuid.uuid4().hex[:8]}"
CSV = (f"source_id,target_id,amount,asset,timestamp,utr\nWSRC,{WALLET},100,INR,2026-12-10T10:00:00+05:30,432918475612\n").encode()
OTHER_EMAIL = f"wallet.other.{uuid.uuid4().hex[:8]}@example.invalid"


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
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


@pytest.fixture(scope="module")
def other_token(client):
    from app.db import SessionLocal
    from app.models import UserRow
    from app.security import hash_password

    with SessionLocal() as session:
        if session.get(UserRow, OTHER_EMAIL) is None:
            session.add(
                UserRow(
                    email=OTHER_EMAIL,
                    password=hash_password("Other@123"),
                    role="Lead Investigator",
                    name="Other Unit Officer",
                    badge="BADGE-908",
                    agency="FIU-IND Sandbox",
                    email_verified=True,
                )
            )
            session.commit()
    res = client.post("/api/v1/auth/login", json={"email": OTHER_EMAIL, "password": "Other@123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


@pytest.fixture(scope="module")
def wallet_case(client, admin_token) -> str:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Wallet Scope Fixture",
            "mobile": "9000000006",
            "email": "wallet.scope@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "wallet scope fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "wallet@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]
    ingested = client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("wallet.csv", io.BytesIO(CSV), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(CSV).hexdigest()},
    )
    assert ingested.status_code == 200, ingested.text
    return case_id


def test_wallet_routes_enforce_case_scope(client, admin_token, other_token, wallet_case):
    own = {"Authorization": f"Bearer {admin_token}"}
    foreign = {"Authorization": f"Bearer {other_token}"}
    hops = client.get(f"/api/hops/{WALLET}", headers=own)
    assert hops.status_code == 200, hops.text
    assert hops.json()["case_id"] == wallet_case
    assert client.get(f"/api/hops/{WALLET}", headers=foreign).status_code == 403
    risk = client.get(f"/api/risk/{WALLET}", headers=own)
    assert risk.status_code == 200, risk.text
    assert risk.json()["case_id"] == wallet_case
    assert client.get(f"/api/risk/{WALLET}", headers=foreign).status_code == 403


def test_wallet_in_no_case_returns_200_empty(client, admin_token):
    headers = {"Authorization": f"Bearer {admin_token}"}
    hops = client.get(f"/api/hops/NO-CASE-{uuid.uuid4().hex}", headers=headers)
    assert hops.status_code == 200, hops.text
    assert hops.json()["nodes"] == []
    assert hops.json()["edges"] == []
    risk = client.get(f"/api/risk/NO-CASE-{uuid.uuid4().hex}", headers=headers)
    assert risk.status_code == 200, risk.text
    assert risk.json()["overall_score"] is None
    assert risk.json()["source"] == "stored_exhibits"
