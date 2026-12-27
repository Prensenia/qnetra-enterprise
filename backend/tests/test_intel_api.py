"""Route tests for graph analytics, the real agent answer and bank CSV auto-map."""

import hashlib
import io
import uuid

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
def _fresh_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def headers(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _file_case(client, smear: str) -> str:
    res = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Intel Route Fixture",
            "mobile": "9000000011",
            "email": f"intel.{smear}@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "intel route fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "intel@upi",
            "suspect_upi": "intel.suspect@upi",
            "amount_inr": 1000,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["case_id"]


def test_bank_header_csv_is_auto_mapped_without_a_bank_label(client, headers):
    case_id = _file_case(client, "hdfc")
    csv = b"Date,Chq./Ref.No.,Amount,From Account,To Account\n24/12/2026,420192830192,1000,ACC_HDFC_A,ACC_HDFC_B\n"
    res = client.post(
        "/api/v1/ingest/batch",
        headers=headers,
        files={"file": ("hdfc.csv", io.BytesIO(csv), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(csv).hexdigest()},
    )
    assert res.status_code == 200, res.text
    assert res.json()["rows"] == 1
    graph = client.get(f"/api/v1/cases/{case_id}/graph", headers=headers).json()
    ids = {node["id"] for node in graph["nodes"]}
    assert {"ACC_HDFC_A", "ACC_HDFC_B"} <= ids


def test_agent_answer_is_computed_not_fixed_text(client, headers):
    case_id = _file_case(client, "agent")
    res = client.post(f"/api/v1/officer/ai-agent/{case_id}", headers=headers, json={"question": ""})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["engine"] == "deterministic_case_intel_v1"
    assert body["ai_used"] is False
    assert body["choke_point"] == "SUSPECT_UPI"
    assert "Cross-case overlap: 0" not in body["analysis"]
    assert "No shared node with another case you can read." in body["analysis"]
    assert isinstance(body["patterns"], list)
    assert "Suggested action:" in body["analysis"]
    assert "deterministic rules over stored exhibits" in body["analysis"]
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    assert any(entry["action"] == "AGENT_ANALYSIS" for entry in trail["entries"])


def test_analytics_route_returns_graph_metrics(client, headers):
    case_id = _file_case(client, "analytics")
    res = client.get(f"/api/v1/cases/{case_id}/graph/analytics", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["case_id"] == case_id
    assert body["node_count"] >= 2
    assert body["cluster_count"] >= 1
    assert isinstance(body["patterns"], list)
    assert isinstance(body["scam_patterns"], list)
    assert "shortest_cashout_path" in body
    assert body["source"] == "case_graph"


def test_graph_route_includes_case_totals_per_asset(client, headers):
    case_id = _file_case(client, f"totals.{uuid.uuid4().hex[:6]}")
    res = client.get(f"/api/v1/cases/{case_id}/graph", headers=headers)
    assert res.status_code == 200, res.text
    totals = res.json()["totals"]
    assert totals["INR"]["amount"] == 1000
    assert totals["INR"]["decimals"] == 2


def test_shared_placeholder_victim_does_not_link_two_complaints(client, headers):
    first = _file_case(client, f"link1.{uuid.uuid4().hex[:6]}")
    second = _file_case(client, f"link2.{uuid.uuid4().hex[:6]}")
    res = client.get(f"/api/v1/cases/{first}/correlations", headers=headers)
    assert res.status_code == 200, res.text
    ids = {item["other_case"] for item in res.json()["correlations"]}
    assert second not in ids
