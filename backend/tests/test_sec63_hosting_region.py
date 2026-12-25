"""Round-7 certificate region: the hosting claim is operator config, never a default.

The certificate used to print "hosted within the territory of India" from an
env default while the live database is Neon (Singapore). With HOSTING_LOCATION
unset it must make no region claim at all; set, it prints exactly that value.
"""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

EVIDENCE = b"utr,amount\n420192830192,470000\n"


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def officer_headers(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _filed_case_with_evidence(client) -> str:
    """One complaint with one stored exhibit, so the export reaches the certificate."""
    from app import ratelimit

    ratelimit.reset()
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Region Test",
            "mobile": "9000000055",
            "email": "region.test@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "region fixture",
            "incident_time": "2026-12-25T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "region@upi",
            "amount_inr": 1000,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    uploaded = client.post(
        f"/api/v1/citizen/cases/{body['case_id']}/evidence",
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={"client_sha256": hashlib.sha256(EVIDENCE).hexdigest(), "upload_token": body["upload_token"]},
    )
    assert uploaded.status_code == 200, uploaded.text
    return body["case_id"]


def test_unset_region_prints_no_india_claim(client, officer_headers, monkeypatch):
    from app.routers import reporting

    monkeypatch.setattr(reporting, "HOSTING_LOCATION", "")
    case_id = _filed_case_with_evidence(client)
    res = client.post("/api/report/sec63-pdf", json={"case_id": case_id}, headers=officer_headers)
    assert res.status_code == 200, res.text
    assert res.content.startswith(b"%PDF")
    assert b"territory of India" not in res.content
    assert b"India" not in res.content
    assert b"no claim about where the data is hosted" in res.content


def test_configured_region_is_printed_as_configured(client, officer_headers, monkeypatch):
    from app.routers import reporting

    # Short enough for one certificate line; the wrapper splits longer values.
    region = "Neon Postgres, AWS Singapore"
    monkeypatch.setattr(reporting, "HOSTING_LOCATION", region)
    case_id = _filed_case_with_evidence(client)
    res = client.post("/api/report/sec63-pdf", json={"case_id": case_id}, headers=officer_headers)
    assert res.status_code == 200, res.text
    assert region.encode() in res.content
    assert b"no claim about where the data is hosted" not in res.content
    # A set region is stated as the operator's storage location, not as an
    # automatic claim of Indian territory.
    assert b"within the territory of India" not in res.content
