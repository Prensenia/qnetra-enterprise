"""No intake path may write a constant risk score as if it were computed.

A literal score on a bank account or wallet is an affirmative finding with no
method behind it, so every node starts UNSCORED unless a tracer computes a value.
"""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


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


def _assert_unscored(nodes):
    assert nodes, "fixture must create nodes"
    for node in nodes:
        assert node.get("risk_score") is None, node
        assert node.get("risk_tier") == "UNSCORED", node


def test_citizen_intake_leaves_every_unscored_node_unscored(client, officer_token):
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Risk Constant Test",
            "mobile": "9000000005",
            "email": "risk.constant@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "constant risk fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "risk@upi",
            "suspect_upi": "suspect@upi",
            "exchange": "WazirX",
            "amount_inr": 100,
            "evidence_contents": ["source_id,target_id,amount,asset,timestamp\nACC_X,ACC_Y,50,INR,2026-12-10T10:00:00+05:30\n"],
        },
    )
    assert created.status_code == 200, created.text
    headers = {"Authorization": f"Bearer {officer_token}"}
    document = client.get(f"/api/v1/citizen/cases/{created.json()['case_id']}", headers=headers).json()
    _assert_unscored(document["nodes"])


def test_ingest_and_webhook_leave_nodes_unscored(client, officer_token):
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Risk Constant Ingest",
            "mobile": "9000000006",
            "email": "risk.ingest@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "constant risk ingest fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "ingest.risk@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]
    headers = {"Authorization": f"Bearer {officer_token}"}
    csv = b"source_id,target_id,amount,asset,timestamp,utr\nACC_A,ACC_B,10,INR,2026-12-10T10:00:00+05:30,432918475612\n"
    res = client.post(
        "/api/v1/ingest/batch",
        headers=headers,
        files={"file": ("statement.csv", io.BytesIO(csv), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(csv).hexdigest()},
    )
    assert res.status_code == 200, res.text
    hook = client.post(
        "/api/v1/ingest/webhook",
        headers=headers,
        json={"case_id": case_id, "source_id": "WH_A", "target_id": "WH_B", "amount": 5, "asset": "INR"},
    )
    assert hook.status_code == 200, hook.text
    document = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers).json()
    imported = [n for n in document["nodes"] if n["id"] in {"ACC_A", "ACC_B", "WH_A", "WH_B"}]
    assert len(imported) == 4
    for node in imported:
        assert node["risk_score"] is None, node
        assert node["risk_tier"] == "UNSCORED", node
