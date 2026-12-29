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


def test_case_for_wallet_prefers_the_callers_unit(monkeypatch):
    """N-04: another unit's case saved first must not give the owning unit a 403."""
    from app import graph_store

    wallet = "W-PREF"
    cases = [
        {"case_id": "other", "owner_agency": "FIU-IND Sandbox", "nodes": [{"id": wallet}], "edges": []},
        {"case_id": "own", "owner_agency": "Cyber Cell Chandigarh", "nodes": [{"id": wallet}], "edges": []},
    ]
    monkeypatch.setattr(graph_store, "list_cases", lambda: cases)
    assert graph_store.get_hops(wallet, agency="Cyber Cell Chandigarh")["case_id"] == "own"
    assert graph_store.get_hops(wallet, agency="FIU-IND Sandbox")["case_id"] == "other"
    # A unit with no matching case still gets the first match, so the route answers 403.
    assert graph_store.get_hops(wallet, agency="Another Unit")["case_id"] == "other"


def test_wallet_in_two_units_returns_the_callers_own_case(client, admin_token, other_token):
    """N-04: a wallet named by two units resolves to the caller's own case."""
    from app.db import SessionLocal
    from app.models import CaseRow
    from app.store import CASES, save_case

    shared = f"SHARED-WALLET-{uuid.uuid4().hex[:8]}"
    foreign = f"TEST-WALLET-F-{uuid.uuid4().hex[:10]}"
    own = f"TEST-WALLET-O-{uuid.uuid4().hex[:10]}"
    base = {"nodes": [{"id": shared, "type": "CryptoWallet", "label": shared}], "edges": []}
    # The other unit's case is saved first, so a first-match lookup would pick it.
    save_case({"case_id": foreign, **base, "owner_agency": "FIU-IND Sandbox"})
    save_case({"case_id": own, **base, "owner_agency": "Cyber Cell Chandigarh"})
    try:
        admin = client.get(f"/api/hops/{shared}", headers={"Authorization": f"Bearer {admin_token}"})
        assert admin.status_code == 200, admin.text
        assert admin.json()["case_id"] == own
        other = client.get(f"/api/hops/{shared}", headers={"Authorization": f"Bearer {other_token}"})
        assert other.status_code == 200, other.text
        assert other.json()["case_id"] == foreign
        risk = client.get(f"/api/risk/{shared}", headers={"Authorization": f"Bearer {admin_token}"})
        assert risk.status_code == 200, risk.text
        assert risk.json()["case_id"] == own
    finally:
        with SessionLocal() as db:
            db.query(CaseRow).filter(CaseRow.case_id.in_([foreign, own])).delete(synchronize_session=False)
            db.commit()
        for key in (foreign, own):
            CASES.pop(key, None)


def test_wallet_address_from_citizen_complaint_resolves_risk_and_hops(client, admin_token):
    """PH-01: a typed wallet address reaches its stored complaint graph."""
    address = f"T_CITIZEN_WALLET_{uuid.uuid4().hex[:10]}"
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Wallet Address Fixture",
            "mobile": "9000000008",
            "email": f"wallet.address.{uuid.uuid4().hex[:8]}@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "typed wallet address fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "wallet.address@upi",
            "suspect_upi": "wallet.address.suspect@upi",
            "suspect_wallet": address,
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]
    headers = {"Authorization": f"Bearer {admin_token}"}
    risk = client.get(f"/api/risk/{address}", headers=headers)
    assert risk.status_code == 200, risk.text
    assert risk.json()["case_id"] == case_id
    assert risk.json()["source"] == "case_graph_rules"
    assert risk.json()["risk_level"] == "LOW"
    assert risk.json()["overall_score"] == 0
    hops = client.get(f"/api/hops/{address}", headers=headers)
    assert hops.status_code == 200, hops.text
    assert hops.json()["case_id"] == case_id
    assert "SUSPECT_WALLET" in {node["id"] for node in hops.json()["nodes"]}
    graph = client.get(f"/api/v1/cases/{case_id}/graph", headers=headers).json()
    node = next(node for node in graph["nodes"] if node["id"] == "SUSPECT_WALLET")
    assert node["label"] == address
    assert node["risk_score"] == risk.json()["overall_score"]
    assert node["risk_tier"] == risk.json()["risk_level"]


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


def test_checksummed_wallet_address_resolves_a_lowercase_node_id(client, admin_token):
    """A pasted checksummed address must find the lowercase node id an import stored."""
    from app.db import SessionLocal
    from app.models import CaseRow
    from app.store import CASES, save_case

    lower = "0x" + uuid.uuid4().hex[:40]
    checksummed = "0x" + lower[2:].upper()
    other = "0x" + uuid.uuid4().hex[:40]
    case_id = f"WI-CHECKSUM-{uuid.uuid4().hex[:8]}"
    save_case(
        {
            "case_id": case_id,
            "owner_agency": "Cyber Cell Chandigarh",
            "nodes": [{"id": lower, "type": "CryptoWallet", "label": lower}, {"id": other, "type": "CryptoWallet", "label": other}],
            "edges": [{"id": "e1", "source": lower, "target": other, "amount": 1, "asset": "ETH", "timestamp": "2026-12-10T10:00:00Z"}],
        }
    )
    try:
        headers = {"Authorization": f"Bearer {admin_token}"}
        hops = client.get(f"/api/hops/{checksummed}", headers=headers)
        assert hops.status_code == 200, hops.text
        assert hops.json()["case_id"] == case_id
        assert hops.json()["hops"], "the checksummed lookup must trace the stored case edges"
        risk = client.get(f"/api/risk/{checksummed}", headers=headers)
        assert risk.status_code == 200, risk.text
        assert risk.json()["case_id"] == case_id
        assert risk.json()["source"] == "case_graph_rules"
        assert risk.json()["overall_score"] is not None
    finally:
        with SessionLocal() as db:
            db.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            db.commit()
        CASES.pop(case_id, None)


def test_known_good_exclusion_matches_the_wallet_in_any_letter_case(client, admin_token):
    """A cleared wallet stays cleared when the address is typed in another case."""
    from app.db import get_case, SessionLocal
    from app.models import CaseRow
    from app.routers.reporting import case_risk
    from app.store import CASES, save_case

    lower = "0x" + uuid.uuid4().hex[:40]
    upper = "0x" + lower[2:].upper()
    other = "0x" + uuid.uuid4().hex[:40]
    case_id = f"WI-KNOWNGOOD-{uuid.uuid4().hex[:8]}"
    save_case(
        {
            "case_id": case_id,
            "owner_agency": "Cyber Cell Chandigarh",
            "nodes": [{"id": lower, "type": "CryptoWallet", "label": lower}, {"id": other, "type": "CryptoWallet", "label": other}],
            "edges": [{"id": "e1", "source": lower, "target": other, "amount": 1, "asset": "ETH", "timestamp": "2026-12-10T10:00:00Z"}],
        }
    )
    try:
        headers = {"Authorization": f"Bearer {admin_token}"}
        marked = client.post(
            f"/api/v1/cases/{case_id}/known-good",
            json={"wallet_id": lower, "reason": "cleared by the investigating officer"},
            headers=headers,
        )
        assert marked.status_code == 200, marked.text
        risk = client.get(f"/api/risk/{upper}", headers=headers)
        assert risk.status_code == 200, risk.text
        assert risk.json()["risk_level"] == "CLEARED", risk.text
        stored = get_case(case_id)
        assert stored is not None
        assert case_risk(stored, upper).get("Composite risk score") == "CLEARED — KNOWN-GOOD EXCLUSION"

        # Clearing the same wallet again in another case replaces the old reason.
        again = client.post(
            f"/api/v1/cases/{case_id}/known-good",
            json={"wallet_id": upper, "reason": "second reason after review"},
            headers=headers,
        )
        assert again.status_code == 200, again.text
        case = get_case(case_id)
        assert case is not None
        assert len(case["known_good"]) == 1
        assert case["known_good"][0]["reason"] == "second reason after review"
    finally:
        with SessionLocal() as db:
            db.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            db.commit()
        CASES.pop(case_id, None)
