"""Problem-hunter round 2: auth, write scope, upload quota, PDF risk and dashboard tier."""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

CASE_BODY = {
    "complainant_name": "Round Two",
    "mobile": "9000000010",
    "email": "round.two@citizen.in",
    "city": "Chandigarh",
    "scam_type": "UPI fraud",
    "narrative": "round two fixture",
    "incident_time": "2026-12-12T10:00:00+05:30",
    "victim_bank": "SBI",
    "victim_upi": "round.two@upi",
    "amount_inr": 100,
}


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


def _login(client, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if res.status_code != 200:
        pytest.skip(f"seed account unavailable: {res.status_code}")
    return res.json()["access_token"]


@pytest.fixture(scope="module")
def admin_headers(client):
    return {"Authorization": f"Bearer {_login(client, 'admin@cybernautics.in', 'Admin@123')}"}


@pytest.fixture(scope="module")
def auditor_headers(client):
    return {"Authorization": f"Bearer {_login(client, 'auditor@cybernautics.in', 'Auditor@123')}"}


def _file_case(client) -> tuple[str, str]:
    created = client.post("/api/v1/citizen/cases", json=CASE_BODY)
    assert created.status_code == 200, created.text
    body = created.json()
    return body["case_id"], body["upload_token"]


def test_vasp_directory_needs_staff(client, admin_headers):
    assert client.get("/api/v1/vasp/directory").status_code == 401
    res = client.get("/api/v1/vasp/directory", headers=admin_headers)
    assert res.status_code == 200, res.text
    assert res.json()["vasps"]


def test_dilution_on_a_case_refuses_read_only_auditor(client, auditor_headers):
    from app.db import SessionLocal, get_case
    from app.models import CaseRow
    from app.store import CASES, save_case

    case_id = f"TEST-DILUTION-{uuid.uuid4().hex[:8]}"
    save_case({"case_id": case_id, "nodes": [], "edges": [], "total_inr": 0})
    try:
        payload = {
            "case_id": case_id,
            "initial_taint_ratio": 0.5,
            "hops": [{"wallet_address": "A", "pre_balance": 100, "received_amount": 100}],
        }
        res = client.post("/api/dilution/calculate", json=payload, headers=auditor_headers)
        assert res.status_code == 403, res.text
        assert "read-only" in res.json()["detail"].lower()
        assert "dilution" not in (get_case(case_id) or {})
        # A pure calculation without a case still works for staff review.
        pure = client.post(
            "/api/dilution/calculate",
            json={"initial_taint_ratio": 0.5, "hops": [{"wallet_address": "A", "pre_balance": 100, "received_amount": 100}]},
            headers=auditor_headers,
        )
        assert pure.status_code == 200, pure.text
    finally:
        with SessionLocal() as session:
            session.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            session.commit()
        CASES.pop(case_id, None)


def test_bogus_upload_tokens_do_not_spend_the_case_upload_quota(client):
    case_id, upload_token = _file_case(client)
    content = b"statement bytes"
    digest = hashlib.sha256(content).hexdigest()
    for _ in range(ratelimit.EVIDENCE_UPLOADS_PER_HOUR + 1):
        rejected = client.post(
            f"/api/v1/citizen/cases/{case_id}/evidence",
            files={"file": ("statement.txt", io.BytesIO(content), "text/plain")},
            data={"client_sha256": digest, "upload_token": "bogus-token"},
        )
        assert rejected.status_code == 403, rejected.text
    allowed = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.txt", io.BytesIO(content), "text/plain")},
        data={"client_sha256": digest, "upload_token": upload_token},
    )
    assert allowed.status_code == 200, allowed.text


def test_sec63_case_risk_resolves_wallet_address_from_node_label():
    from app.routers.reporting import case_risk

    address = "T_CITIZEN_WALLET_R2"
    case = {
        "case_id": "CASE-LABEL",
        "nodes": [
            {"id": "SUSPECT_WALLET", "type": "CryptoWallet", "label": address, "risk_score": 0, "risk_tier": "LOW"},
            {"id": "MIXER_R2", "type": "Mixer", "label": "Mixer", "risk_score": 95, "risk_tier": "CRITICAL"},
        ],
        "edges": [{"id": "e1", "source": "SUSPECT_WALLET", "target": "MIXER_R2", "amount": 100, "asset": "USDT"}],
    }
    by_label = case_risk(case, address)
    assert by_label["Target entity"] == address
    # Mixer reachable (+20) and a reachable CRITICAL node (+20) fire: 40 ELEVATED.
    assert by_label["Composite risk score"].startswith("40/100 (ELEVATED)")
    assert case_risk(case, "SUSPECT_WALLET")["Composite risk score"] == by_label["Composite risk score"]
    assert case_risk(case, None) == {}


def test_dashboard_queue_reports_the_recorded_tier_not_always_high(client, admin_headers):
    from app.db import SessionLocal
    from app.models import CaseRow
    from app.store import CASES, save_case

    case_id = f"TEST-TIER-{uuid.uuid4().hex[:8]}"
    save_case(
        {
            "case_id": case_id,
            "title": "Tier Fixture",
            "complainant": {"name": "Tier"},
            "total_inr": 5000,
            "nodes": [
                {"id": "T_LOW", "type": "BankAccount", "risk_tier": "LOW"},
                {"id": "T_UNSCORED", "type": "UPI", "risk_tier": "UNSCORED"},
            ],
            "edges": [],
        }
    )
    try:
        res = client.get("/api/v1/dashboard/summary?limit=500", headers=admin_headers)
        assert res.status_code == 200, res.text
        row = next(item for item in res.json()["bridge_queue"] if item["case_id"] == case_id)
        assert row["risk_tier"] == "LOW"
    finally:
        with SessionLocal() as session:
            session.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            session.commit()
        CASES.pop(case_id, None)


def test_register_refuses_a_blank_or_malformed_email(client):
    for email in ("", "   ", "not-an-email", "a b@example.in", "@example.in"):
        res = client.post("/api/v1/auth/register", json={"name": "Bad Email", "email": email, "password": "Password@123"})
        assert res.status_code == 400, (email, res.status_code, res.text)
        assert "email" in res.json()["detail"].lower()


def test_citizen_case_refuses_a_negative_amount(client):
    res = client.post("/api/v1/citizen/cases", json={**CASE_BODY, "amount_inr": -50})
    assert res.status_code == 422, res.text


def test_sec63_case_risk_matches_a_checksummed_wallet_address():
    """A pasted checksummed address must find the case's lowercase node id."""
    from app.routers.reporting import case_risk

    node_id = "0x" + "ab" * 20
    checksummed = "0x" + "AB" * 20
    case = {
        "case_id": "CASE-CHECKSUM",
        "nodes": [
            {"id": node_id, "type": "CryptoWallet", "label": node_id, "risk_score": 0, "risk_tier": "LOW"},
            {"id": "MIXER_R2", "type": "Mixer", "label": "Mixer", "risk_score": 95, "risk_tier": "CRITICAL"},
        ],
        "edges": [{"id": "e1", "source": node_id, "target": "MIXER_R2", "amount": 100, "asset": "USDT"}],
    }
    by_id = case_risk(case, node_id)
    assert by_id["Composite risk score"].startswith("40/100 (ELEVATED)")
    assert case_risk(case, checksummed)["Composite risk score"] == by_id["Composite risk score"]
