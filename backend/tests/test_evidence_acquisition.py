"""Evidence type comes from the bytes, and the acquisition fields are stored.

Covers FF-09/FF-10/FF-14/FF-15: magic-byte type detection, per-route allowlist
with an audited rejection reason, and acquisition fields on the upload.
"""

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


def _filed_case(client) -> tuple[str, str]:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Acquisition Fixture",
            "mobile": "9000000011",
            "email": "acquisition.fixture@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "acquisition fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "acquisition@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    return body["case_id"], body["upload_token"]


def test_sniff_uses_magic_bytes_not_the_extension():
    from app.evidence_types import sniff_evidence_type

    assert sniff_evidence_type(b"%PDF-1.7 ...", "statement.csv") == "pdf"
    assert sniff_evidence_type(b"\x89PNG\r\n\x1a\nrest", "x.txt") == "png"
    assert sniff_evidence_type(b"\xff\xd8\xff\xe0", "x") == "jpeg"
    assert sniff_evidence_type(b"GIF89a...", "x") == "gif"
    assert sniff_evidence_type(b"PK\x03\x04rest", "book.xlsx") == "xlsx"
    assert sniff_evidence_type(b"PK\x03\x04rest", "book.zip") == "zip"
    assert sniff_evidence_type(b"a,b\n1,2\n", "statement.csv") == "text"
    assert sniff_evidence_type(b"\x00\x01\x02\x03", "payload.bin") == "unknown"


def test_upload_stores_acquisition_fields_and_detected_type(client, token):
    case_id, upload_token = _filed_case(client)
    # A PDF body with a .csv name: the stored type must be pdf from the bytes.
    content = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
    res = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(content), "text/csv")},
        data={
            "client_sha256": hashlib.sha256(content).hexdigest(),
            "upload_token": upload_token,
            "exhibit_number": "P-1",
            "source_custodian": "Branch Manager, SBI",
            "acquisition_tool": "dd",
            "acquisition_tool_version": "1.0",
            "captured_at": "2026-12-10T10:00:00+05:30",
            "hash_before": "a" * 64,
        },
    )
    assert res.status_code == 200, res.text

    from app.db import SessionLocal
    from app.models import EvidenceFile

    with SessionLocal() as db:
        row = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).one()
        assert row.file_type == "pdf"
        assert row.exhibit_number == "P-1"
        assert row.source_custodian == "Branch Manager, SBI"
        assert row.acquisition_tool == "dd"
        assert row.acquisition_tool_version == "1.0"
        assert row.captured_at == "2026-12-10T10:00:00+05:30"
        assert row.hash_before == "a" * 64

    headers = {"Authorization": f"Bearer {token}"}
    trail_res = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers)
    trail = trail_res.json()
    assert "entries" in trail, trail_res.text
    uploads = [e for e in trail["entries"] if e["action"] == "EVIDENCE_UPLOAD"]
    assert uploads and "type=pdf" in uploads[-1]["details"]
    assert "exhibit=P-1" in uploads[-1]["details"]
    assert "hash_before=" + "a" * 64 in uploads[-1]["details"]


def test_citizen_upload_rejects_disallowed_type_with_audit(client, token):
    case_id, upload_token = _filed_case(client)
    content = b"\x00\x01\x02\x03binary"
    res = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("payload.exe", io.BytesIO(content), "application/octet-stream")},
        data={"client_sha256": hashlib.sha256(content).hexdigest(), "upload_token": upload_token},
    )
    assert res.status_code == 400
    assert "not allowed" in res.json()["detail"]

    headers = {"Authorization": f"Bearer {token}"}
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    rejected = [e for e in trail.get("entries", []) if e["action"] == "EVIDENCE_REJECTED" and "detected=unknown" in e["details"]]
    assert rejected, "a blocked type must leave a reason in the audit trail"

