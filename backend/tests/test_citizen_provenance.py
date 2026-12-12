"""A complaint typed by a citizen is not a confirmed transfer.

The two edges in create_citizen_case were stamped "confirmed" while no exhibit
existed, which is a claim the state cannot support in court.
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


def test_citizen_edges_stay_alleged_without_an_exhibit(client):
    from app import ratelimit  # noqa: F401  (fixture resets the window above)

    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Provenance Citizen",
            "mobile": "9000000004",
            "email": "citizen.provenance@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "typed by the victim",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "victim@upi",
            "suspect_upi": "suspect@upi",
            "amount_inr": 5000,
            "utrs": ["432918475612"],
            "evidence_contents": ["source_id,target_id,amount,asset,timestamp,utr\nA,B,100,INR,2026-12-10T10:00:00+05:30,432918475612\n"],
        },
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]

    login = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if login.status_code != 200:
        pytest.skip(f"seed officer not available: {login.status_code}")
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    document = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers).json()

    assert document["edges"], "the fixture must create edges"
    for edge in document["edges"]:
        assert edge["verification_status"] == "alleged", edge
        assert edge["evidence_type"] != "confirmed", edge
        # No stored exhibit exists at filing time, so no reference may be claimed.
        assert edge.get("evidence_reference") is None, edge
