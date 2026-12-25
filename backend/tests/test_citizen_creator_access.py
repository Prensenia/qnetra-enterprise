"""A self-registered citizen can read and download its own complaint.

Public registration leaves email_verified false, so the creator recorded from the
bearer token is the only proof the account filed the case. A different account
must still get 403, and a case filed anonymously still needs its receipt token.
"""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

EVIDENCE = b"utr,amount\n111122223333,987654\n"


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


def _register(client, email: str, name: str = "Citizen Owner") -> str:
    """Register a fresh self-registered citizen and return its bearer token."""
    res = client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "Citizen@123", "role": "Citizen"},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _complaint(email: str, name: str = "Citizen Owner") -> dict:
    """Build one minimal complaint payload for the named email."""
    return {
        "complainant_name": name,
        "mobile": "9000000021",
        "email": email,
        "city": "Chandigarh",
        "scam_type": "UPI fraud",
        "narrative": "citizen creator fixture",
        "incident_time": "2026-12-10T10:00:00+05:30",
        "victim_bank": "SBI",
        "victim_upi": "owner@upi",
        "amount_inr": 2500,
    }


def _file_case(client, email: str, token: str = "") -> dict:
    """File a complaint, with the bearer token when the caller is signed in."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    created = client.post("/api/v1/citizen/cases", json=_complaint(email), headers=headers)
    assert created.status_code == 200, created.text
    return created.json()


def _upload(client, case_id: str, token: str = "", upload_token: str = "") -> dict:
    """Upload one CSV exhibit and return the receipt body."""
    data = {"client_sha256": hashlib.sha256(EVIDENCE).hexdigest()}
    if upload_token:
        data["upload_token"] = upload_token
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    res = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        headers=headers,
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data=data,
    )
    assert res.status_code == 200, res.text
    return res.json()


def _staff_token(client, agency: str, suffix: str) -> str:
    """Create a staff account for one unit and return its bearer token."""
    from app.db import SessionLocal
    from app.models import UserRow
    from app.security import hash_password

    email = f"staff.{suffix}.{uuid.uuid4().hex[:8]}@example.invalid"
    with SessionLocal() as session:
        session.add(
            UserRow(
                email=email,
                password=hash_password("Staff@123"),
                role="Lead Investigator",
                name="Scope Staff",
                badge="BADGE-777",
                agency=agency,
                email_verified=True,
            )
        )
        session.commit()
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "Staff@123"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_upload_receipt_carries_evidence_id(client):
    """The upload receipt names the created evidence row and keeps old fields."""
    email = f"receipt.{uuid.uuid4().hex[:8]}@qnetra.test"
    token = _register(client, email)
    created = _file_case(client, email, token)
    receipt = _upload(client, created["case_id"], token=token)
    assert receipt["status"] == "ok"
    assert receipt["server_sha256"] == hashlib.sha256(EVIDENCE).hexdigest()
    assert receipt["filename"] == "statement.csv"
    assert receipt["size_bytes"] == len(EVIDENCE)
    assert receipt["id"]
    detail = client.get(
        f"/api/v1/citizen/cases/{created['case_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert detail.status_code == 200, detail.text
    evidence = detail.json()["evidence"]
    assert len(evidence) == 1
    assert evidence[0]["id"] == receipt["id"]
    assert evidence[0]["sha256"] == receipt["server_sha256"]
    assert evidence[0]["size_bytes"] == len(EVIDENCE)
    assert evidence[0]["uploaded_at"]


def test_unverified_creator_reads_lists_and_downloads_own_evidence(client):
    """An unverified account reads, lists and downloads the case it filed."""
    from app.db import load_audit_rows

    email = f"owner.{uuid.uuid4().hex[:8]}@qnetra.test"
    token = _register(client, email)
    created = _file_case(client, email, token)
    case_id = created["case_id"]
    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers={"Authorization": f"Bearer {token}"})
    assert detail.status_code == 200, detail.text
    assert detail.json()["case_id"] == case_id
    listed = client.get("/api/v1/citizen/cases", headers={"Authorization": f"Bearer {token}"})
    assert listed.status_code == 200, listed.text
    assert case_id in {row["case_id"] for row in listed.json()}

    receipt = _upload(client, case_id, token=token)
    headers = {"Authorization": f"Bearer {token}"}
    download = client.get(f"/api/v1/cases/{case_id}/evidence/{receipt['id']}/download", headers=headers)
    assert download.status_code == 200, download.text
    assert download.content == EVIDENCE
    rows = [r for r in load_audit_rows() if r["action"] == "EVIDENCE_DOWNLOAD" and receipt["id"] in (r.get("details") or "")]
    assert rows, "download must write an EVIDENCE_DOWNLOAD audit row"
    assert rows[-1]["user_email"] == email
    assert rows[-1]["role"] == "Citizen"


def test_other_unverified_citizen_gets_403_on_case_and_evidence(client):
    """A different unverified account stays out of a case it did not create."""
    owner = f"owner.{uuid.uuid4().hex[:8]}@qnetra.test"
    other = f"other.{uuid.uuid4().hex[:8]}@qnetra.test"
    owner_token = _register(client, owner, name="Owner")
    other_token = _register(client, other, name="Other")
    case_id = _file_case(client, owner, owner_token)["case_id"]
    receipt = _upload(client, case_id, token=owner_token)
    headers = {"Authorization": f"Bearer {other_token}"}
    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers)
    assert detail.status_code == 403, detail.text
    assert detail.json()["detail"] == "Not your case"
    download = client.get(f"/api/v1/cases/{case_id}/evidence/{receipt['id']}/download", headers=headers)
    assert download.status_code == 403, download.text
    listed = client.get("/api/v1/citizen/cases", headers=headers)
    assert listed.status_code == 200, listed.text
    assert case_id not in {row["case_id"] for row in listed.json()}


def test_anonymous_filed_case_still_needs_receipt_token(client):
    """A case filed with no bearer token has no creator and needs its token.

    Round 7: the victim who then registers the same address stays locked out
    (there is no verification flow), so the 403 must point only at the receipt
    token and not at an email verification that does not exist.
    """
    email = f"anonymous.{uuid.uuid4().hex[:8]}@qnetra.test"
    token = _register(client, email)
    created = _file_case(client, email)
    case_id = created["case_id"]
    receipt = _upload(client, case_id, upload_token=created["upload_token"])
    headers = {"Authorization": f"Bearer {token}"}
    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers)
    assert detail.status_code == 403, detail.text
    assert "receipt token" in detail.json()["detail"]
    assert "Verify this email" not in detail.json()["detail"]
    download = client.get(f"/api/v1/cases/{case_id}/evidence/{receipt['id']}/download", headers=headers)
    assert download.status_code == 403, download.text
    listed = client.get("/api/v1/citizen/cases", headers=headers)
    assert listed.status_code == 200, listed.text
    assert case_id not in {row["case_id"] for row in listed.json()}
    with_token = client.get(
        f"/api/v1/citizen/cases/{case_id}",
        params={"receipt_token": created["receipt_token"]},
    )
    assert with_token.status_code == 200, with_token.text
    assert with_token.json()["case_id"] == case_id


def test_staff_scope_and_machine_key_on_download_unchanged(client):
    """The owning unit still downloads; another unit and a machine key still fail."""
    from app.store import add_api_key

    email = f"staffcase.{uuid.uuid4().hex[:8]}@qnetra.test"
    token = _register(client, email)
    case_id = _file_case(client, email, token)["case_id"]
    receipt = _upload(client, case_id, token=token)
    owning = _staff_token(client, "Cyber Cell Chandigarh", "own")
    foreign = _staff_token(client, "FIU-IND Sandbox", "foreign")
    path = f"/api/v1/cases/{case_id}/evidence/{receipt['id']}/download"
    own_res = client.get(path, headers={"Authorization": f"Bearer {owning}"})
    assert own_res.status_code == 200, own_res.text
    assert own_res.content == EVIDENCE
    foreign_res = client.get(path, headers={"Authorization": f"Bearer {foreign}"})
    assert foreign_res.status_code == 403, foreign_res.text
    assert "another unit" in foreign_res.json()["detail"].lower()
    key = add_api_key("download test", "Cyber Cell Chandigarh")
    machine_res = client.get(path, headers={"X-API-Key": key["key"]})
    assert machine_res.status_code == 401, machine_res.text
