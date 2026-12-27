"""Contract tests for the dashboard, forensics and reporting routers.

The dashboard test pins the fix for a case with no stored asset total: summing
it used to raise and turn the officer queue into a 500.
"""

import pytest

pytest.importorskip("sqlalchemy")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def headers(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@cybernautics.in", "password": "Admin@123"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_dashboard_summary_survives_a_case_with_no_usdt_total(client, headers):
    response = client.get("/api/v1/dashboard/summary", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["active_investigations"], int)
    assert isinstance(body["traced_totals"], dict)
    assert isinstance(body["traced_totals"].get("INR", {}).get("amount", 0), (int, float))
    assert isinstance(body["bridge_queue"], list)
    for row in body["bridge_queue"]:
        assert isinstance(row["totals"], dict)
        assert isinstance(row["totals"].get("INR", {}).get("amount", 0), (int, float))
        assert row["case_id"]


def test_dashboard_bridge_queue_is_paged(client, headers):
    """P08-F01: bridge_queue accepts limit and offset and reports the total."""
    response = client.get("/api/v1/dashboard/summary?limit=1&offset=0", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert len(body["bridge_queue"]) <= 1
    assert body["bridge_queue_limit"] == 1
    assert body["bridge_queue_offset"] == 0
    assert body["bridge_queue_total"] >= len(body["bridge_queue"])
    page2 = client.get("/api/v1/dashboard/summary?limit=1&offset=1", headers=headers)
    assert page2.status_code == 200
    assert len(page2.json()["bridge_queue"]) <= 1


def test_forensics_hops_returns_graph_shape(client, headers):
    response = client.get("/api/hops/victim_sbi_9812", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["nodes"], list)
    assert isinstance(body["edges"], list)
    assert body["source"] in {"neo4j", "case", "stored_exhibits"}


def test_reporting_refuses_an_unknown_case_by_name(client, headers):
    response = client.post(
        "/api/report/sec63-pdf",
        headers=headers,
        json={"case_id": "CASE-DOES-NOT-EXIST", "io_name": "IO Test", "examiner_name": "Examiner Test"},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Case not found"
