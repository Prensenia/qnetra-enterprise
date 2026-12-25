"""Round-7 oversight access: an auditor reads across units but writes nothing.

Intake assigns every complaint to Cyber Cell Chandigarh, while the auditor's
agency is FIU-IND Sandbox, so the unit check used to hide the whole queue from
oversight. The read is exempt for oversight roles; every write keeps the check.
"""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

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


@pytest.fixture(autouse=True)
def _fresh_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def auditor_headers(client):
    res = client.post("/api/v1/auth/login", json={"email": "auditor@cybernautics.in", "password": "Auditor@123"})
    if res.status_code != 200:
        pytest.skip(f"seed auditor not available: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _file_intake_case(client) -> str:
    """One anonymous complaint: intake assigns it to the Cyber Cell desk."""
    res = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Oversight Fixture",
            "mobile": "9000000044",
            "email": f"oversight.{uuid.uuid4().hex[:8]}@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "oversight fixture",
            "incident_time": "2026-12-25T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "oversight@upi",
            "amount_inr": 1000,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["case_id"]


def test_auditor_reads_a_case_owned_by_the_intake_unit(client, auditor_headers):
    """The FIU-IND auditor can read a case the unit check used to hide."""
    case_id = _file_intake_case(client)
    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers=auditor_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["owner_agency"] == "Cyber Cell Chandigarh"
    trail = client.get(f"/api/v1/cases/{case_id}/audit", headers=auditor_headers)
    assert trail.status_code == 200, trail.text
    queue = client.get("/api/v1/citizen/cases", headers=auditor_headers)
    assert queue.status_code == 200, queue.text
    assert case_id in {row["case_id"] for row in queue.json()}


def test_auditor_writes_on_that_case_are_still_refused(client, auditor_headers):
    """The exemption is read-only: every mutating route keeps the unit check."""
    case_id = _file_intake_case(client)
    upload = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        headers=auditor_headers,
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={"client_sha256": hashlib.sha256(EVIDENCE).hexdigest()},
    )
    assert upload.status_code == 403, upload.text
    assert "another unit" in upload.json()["detail"].lower()
    export = client.post("/api/report/sec63-pdf", json={"case_id": case_id}, headers=auditor_headers)
    assert export.status_code == 403, export.text
    notice = client.post(f"/api/v1/cases/{case_id}/generate-notice", headers=auditor_headers, json={"target": "VASP"})
    assert notice.status_code == 403, notice.text
    dilution = client.post(
        "/api/dilution/calculate",
        headers=auditor_headers,
        json={
            "case_id": case_id,
            "initial_taint_ratio": 1.0,
            "hops": [{"wallet_address": "TXYZ", "pre_balance": 0, "received_amount": 100}],
        },
    )
    assert dilution.status_code == 403, dilution.text


def test_a_foreign_writer_is_still_scoped_on_read_and_write(client):
    """A writable role from another agency stays out of the unit's cases."""
    from app.db import SessionLocal
    from app.models import UserRow
    from app.security import hash_password

    email = f"foreign.writer.{uuid.uuid4().hex[:8]}@example.invalid"
    with SessionLocal() as session:
        session.add(
            UserRow(
                email=email,
                password=hash_password("Foreign@123"),
                role="Lead Investigator",
                name="Foreign Writer",
                badge="BADGE-909",
                agency="Some Other Unit",
                email_verified=True,
            )
        )
        session.commit()
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "Foreign@123"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    case_id = _file_intake_case(client)
    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers)
    assert detail.status_code == 403, detail.text
    notice = client.post(f"/api/v1/cases/{case_id}/generate-notice", headers=headers, json={"target": "VASP"})
    assert notice.status_code == 403, notice.text
