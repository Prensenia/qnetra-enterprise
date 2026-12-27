"""A typed wallet gets no fixed score and no guessed exchange rate.

The complaint form used to give every typed wallet risk 85 and divide the loss
by a hardcoded 90 rupees per USDT, so two victims with one sentence and no file
produced a confident number.
"""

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


def _complaint(amount: float = 9000) -> dict:
    return {
        "complainant_name": "Amount Test",
        "mobile": "9000000005",
        "email": "amount.test@citizen.in",
        "city": "Chandigarh",
        "scam_type": "UPI fraud",
        "narrative": "typed address only",
        "incident_time": "2026-12-10T10:00:00+05:30",
        "victim_bank": "SBI",
        "victim_upi": "amount@upi",
        "suspect_upi": "suspect@upi",
        "suspect_wallet": "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t",
        "amount_inr": amount,
    }


def _officer_headers(client) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _wallet(document: dict) -> dict:
    return next(node for node in document["nodes"] if node["id"] == "SUSPECT_WALLET")


def test_without_a_configured_rate_the_crypto_amount_is_unknown(client, monkeypatch):
    from app.routers import citizen

    monkeypatch.setattr(citizen, "usdt_inr_rate", lambda: None)
    created = client.post("/api/v1/citizen/cases", json=_complaint(9000))
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]

    document = client.get(f"/api/v1/citizen/cases/{case_id}", headers=_officer_headers(client)).json()
    wallet = _wallet(document)
    assert wallet["amount"] is None
    assert wallet["asset"] is None
    assert wallet["decimals"] is None
    assert "no USDT_INR_RATE" in wallet["metadata"]["usdt_amount_status"]
    assert "USDT" not in document["totals"]
    assert document["totals"]["INR"]["amount"] == pytest.approx(9000.0)
    crypto_edges = [edge for edge in document["edges"] if edge["asset"] == "USDT"]
    assert crypto_edges and all(edge["amount"] is None and edge["decimals"] == 6 for edge in crypto_edges)
    # The rule engine scores the stored complaint graph, not a live chain feed.
    assert wallet["risk_score"] == 0
    assert wallet["risk_tier"] == "LOW"
    assert "explainable rules" in wallet["metadata"]["score_basis"]


def test_a_configured_rate_is_used_and_the_rule_engine_scores_the_graph(client, monkeypatch):
    from app.routers import citizen

    monkeypatch.setattr(citizen, "usdt_inr_rate", lambda: 90.0)
    created = client.post("/api/v1/citizen/cases", json=_complaint(9000))
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]

    document = client.get(f"/api/v1/citizen/cases/{case_id}", headers=_officer_headers(client)).json()
    wallet = _wallet(document)
    assert wallet["amount"] == pytest.approx(100.0)
    assert wallet["asset"] == "USDT"
    assert wallet["decimals"] == 6
    assert document["totals"]["USDT"]["amount"] == pytest.approx(100.0)
    assert document["totals"]["USDT"]["decimals"] == 6
    assert wallet["risk_score"] == 0
    assert wallet["risk_tier"] == "LOW"
