"""The dilution route rejects impossible input and returns the formula."""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


@pytest.fixture(autouse=True)
def _fresh_limits():
    from app import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()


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
def token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def test_valid_dilution_returns_formula_and_tainted_amount(client, token):
    res = client.post(
        "/api/dilution/calculate",
        json={"initial_taint_ratio": 0.6, "hops": [{"wallet_address": "A", "pre_balance": 400, "received_amount": 600}]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["steps"][0]["new_ratio"] == pytest.approx(0.36)
    assert body["steps"][0]["tainted_amount"] == pytest.approx(360)
    assert "formula" in body
    assert body["method"] == "proportional_dilution_v1"
    assert "pre-balance is treated as clean" in body["method_reason"].lower()


def _filed_case(client) -> tuple[str, str]:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Dilution Record",
            "mobile": "9000000007",
            "email": "dilution.record@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "dilution record fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "dilution@upi",
            "amount_inr": 1000,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    return body["case_id"], body["upload_token"]


def test_case_dilution_is_stored_with_inputs_and_author(client, token):
    case_id, _ = _filed_case(client)
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "case_id": case_id,
        "initial_taint_ratio": 0.6,
        "hops": [{"wallet_address": "A", "pre_balance": 400, "received_amount": 600}],
    }
    res = client.post("/api/dilution/calculate", json=payload, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["method"] == "proportional_dilution_v1"
    assert res.json()["method_reason"]
    assert res.json()["author"] == "admin@cybernautics.in"

    document = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers).json()
    stored = document["dilution"]
    assert stored["final_ratio"] == pytest.approx(0.36)
    assert stored["hop_inputs"][0]["wallet_address"] == "A"
    assert stored["author"] == "admin@cybernautics.in"
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    assert any(e["action"] == "CALCULATE_DILUTION" for e in trail["entries"])


def test_sec63_dossier_prints_the_recorded_case_dilution(client, token):
    case_id, upload_token = _filed_case(client)
    evidence = b"utr,amount\n420192830192,600\n"
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(evidence), "text/csv")},
        data={"client_sha256": hashlib.sha256(evidence).hexdigest(), "upload_token": upload_token},
    )
    assert uploaded.status_code == 200, uploaded.text
    headers = {"Authorization": f"Bearer {token}"}
    calc = client.post(
        "/api/dilution/calculate",
        json={
            "case_id": case_id,
            "initial_taint_ratio": 0.6,
            "hops": [{"wallet_address": "A", "pre_balance": 400, "received_amount": 600}],
        },
        headers=headers,
    )
    assert calc.status_code == 200, calc.text
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert b"ANNEXURE IV - PROPORTIONAL DILUTION MATH" in res.content
    assert b"Method: proportional dilution - proportional_dilution_v1" in res.content
    assert b"pre-balance is treated as clean" in res.content.lower()
    assert b"Initial taint ratio: 60.0%" in res.content
    assert b"Final traceable taint: 36.0%" in res.content
    assert b"No dilution calculation is recorded" not in res.content


def test_hop_read_on_unknown_wallet_is_audited(client, token):
    from app.store import AUDIT_LOGS

    headers = {"Authorization": f"Bearer {token}"}
    before = len(AUDIT_LOGS)
    res = client.get("/api/hops/WALLET_NOT_IN_ANY_CASE", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "stored_exhibits"
    assert res.json()["nodes"] == []
    new_rows = AUDIT_LOGS[before:]
    assert any(row["action"] == "READ_HOPS" and "WALLET_NOT_IN_ANY_CASE" in row["details"] for row in new_rows)


def test_known_good_exclusion_clears_risk_with_reason_and_audit(client, token):
    case_id, _ = _filed_case(client)
    headers = {"Authorization": f"Bearer {token}"}
    wallet = "KG_WALLET_" + case_id.replace("-", "_")
    hook = client.post(
        "/api/v1/ingest/webhook",
        headers=headers,
        json={"case_id": case_id, "source_id": wallet, "target_id": wallet + "_T", "amount": 10, "asset": "INR"},
    )
    assert hook.status_code == 200, hook.text
    before = client.get(f"/api/risk/{wallet}", headers=headers).json()
    # One stored transfer with no mixer, bridge, cluster or fan-out rule gives 0 LOW.
    assert before["risk_level"] == "LOW"
    assert before["overall_score"] == 0
    marked = client.post(
        f"/api/v1/cases/{case_id}/known-good",
        headers=headers,
        json={"wallet_id": wallet, "reason": "verified salary account, bank letter on file"},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["author"] == "admin@cybernautics.in"
    after = client.get(f"/api/risk/{wallet}", headers=headers).json()
    assert after["risk_level"] == "CLEARED"
    assert after["overall_score"] is None
    assert "excluded: verified salary account, bank letter on file" in after["score_basis"]
    assert after["exclusion"]["reason"] == "verified salary account, bank letter on file"
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    assert any(e["action"] == "MARK_KNOWN_GOOD" and wallet in e["details"] for e in trail["entries"])
    blank = client.post(
        f"/api/v1/cases/{case_id}/known-good",
        headers=headers,
        json={"wallet_id": wallet, "reason": "   "},
    )
    assert blank.status_code == 422


def test_invalid_ratio_and_negative_balance_are_422(client, token):
    headers = {"Authorization": f"Bearer {token}"}
    bad_ratio = client.post(
        "/api/dilution/calculate",
        json={"initial_taint_ratio": 1.5, "hops": []},
        headers=headers,
    )
    assert bad_ratio.status_code == 422
    bad_balance = client.post(
        "/api/dilution/calculate",
        json={"initial_taint_ratio": 0.5, "hops": [{"wallet_address": "A", "pre_balance": -5, "received_amount": 10}]},
        headers=headers,
    )
    assert bad_balance.status_code == 422
