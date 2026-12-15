"""The P2P correlation route needs staff access and leaves an audit row."""

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:  # database down, migrations failed
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def officer_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


@pytest.fixture(scope="module")
def citizen_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "victim.demo@citizen.in", "password": "Citizen@123"})
    if res.status_code != 200:
        pytest.skip(f"seed citizen not available: {res.status_code}")
    return res.json()["access_token"]


PAYLOAD = {
    "case_id": "CP-CYBER-2026-001",
    "bank_rows": [
        {
            "timestamp": "2026-09-08T10:31:04Z",
            "amount": 470000,
            "utr": "420192830192",
            "counterparty": "WazirX",
            "direction": "debit",
        }
    ],
    "chain_transfers": [
        {
            "tx_hash": "0xabc123",
            "timestamp": "2026-09-08T10:34:23Z",
            "from": "0xhotwallet",
            "to": "0xdeposit",
            "amount": 5200,
            "token": "USDT",
            "chain": "ethereum",
            "exchange": "WazirX",
        }
    ],
    "usdt_inr_rate": 90.3846,
    "rate_source": "exchange daily average",
    "rate_date": "2026-09-08",
}


def test_officer_gets_hypothesis_with_reasons_and_an_audit_row(client, officer_token):
    headers = {"Authorization": f"Bearer {officer_token}"}
    res = client.post("/api/v1/correlate/p2p", json=PAYLOAD, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "deterministic_engine"
    assert body["ai_used"] is False
    assert body["candidate_count"] == 1
    match = body["candidates"][0]
    assert match["hypothesis"] is True
    assert match["confidence"] == "high"
    assert match["reasons"]
    assert "BNSS" in match["legal_disclaimer"]
    assert match["does_not_prove"]

    trail = client.get("/api/v1/cases/CP-CYBER-2026-001/audit-trail", headers=headers).json()
    actions = [e["action"] for e in trail["entries"]]
    assert "CORRELATE_P2P" in actions


def test_a_citizen_cannot_run_correlation(client, citizen_token):
    res = client.post("/api/v1/correlate/p2p", json=PAYLOAD, headers={"Authorization": f"Bearer {citizen_token}"})
    assert res.status_code == 403, res.text


def test_input_validation_rejects_bad_amount(client, officer_token):
    bad = {**PAYLOAD, "bank_rows": [{"timestamp": "2026-09-08T10:31:04Z", "amount": -1}]}
    res = client.post("/api/v1/correlate/p2p", json=bad, headers={"Authorization": f"Bearer {officer_token}"})
    assert res.status_code == 422
