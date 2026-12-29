"""Section 63(4) export: evidence is verified from the stored blob.

Needs the Postgres from docker-compose. If it is not reachable the module is
skipped with that reason instead of failing for the wrong cause.
"""

import hashlib
import io
import os
from pathlib import Path

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

EVIDENCE = b"utr,amount\n420192830192,470000\n"


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:  # database down, migrations failed
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _fresh_limits():
    # This module files complaints of its own; the shared per-IP window must not
    # decide whether the export tests run.
    from app import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def officer_token(client):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@cybernautics.in", "password": "Admin@123"},
    )
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def _filed_case_with_evidence(client):
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Sec63 Test",
            "mobile": "9000000000",
            "email": "sec63.test@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "test fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "test@upi",
            "amount_inr": 1000,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    case_id = body["case_id"]
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={
            "client_sha256": hashlib.sha256(EVIDENCE).hexdigest(),
            "upload_token": body["upload_token"],
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    return case_id


def test_sec63_export_is_built_from_stored_evidence(client, officer_token):
    case_id = _filed_case_with_evidence(client)
    headers = {"Authorization": f"Bearer {officer_token}"}
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "target_wallet": "VICTIM"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF")
    # The digest in the document is the digest of the bytes we uploaded.
    assert hashlib.sha256(EVIDENCE).hexdigest().encode() in res.content

    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    exports = [e for e in trail["entries"] if e.get("action") == "EXPORT_PDF"]
    assert exports, "export must leave an audit row"

    digest = hashlib.sha256(res.content).hexdigest()
    assert digest in exports[-1]["details"]

    # The report row and that audit row are written by one transaction, so the
    # row must exist and name the same bytes the caller received.
    from app.db import SessionLocal
    from app.models import GeneratedReport

    with SessionLocal() as db:
        report = db.query(GeneratedReport).filter(GeneratedReport.case_id == case_id).first()
        assert report is not None, "export must leave a report row"
        assert report.pdf_sha256 == digest
        assert report.report_id in exports[-1]["details"]


def test_certificate_states_that_no_signature_is_embedded(client, officer_token):
    """A blank signature line reads as a signed certificate; the text now says otherwise.

    The PDF streams are uncompressed so this exhibit stays grep-able.
    """
    case_id = _filed_case_with_evidence(client)
    headers = {"Authorization": f"Bearer {officer_token}"}
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "target_wallet": "VICTIM"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert b"not applied to this electronic copy" in res.content
    assert b"signed by hand on the printed copy" in res.content
    assert b"____________________________" not in res.content


def test_a_tampered_audit_row_blocks_the_sec63_export(client, officer_token):
    """Custody is only as good as the ledger the certificate cites.

    The row is edited in the table, not in the process cache, so this proves the
    export reads the stored chain and recomputes the keyed digest.
    """
    from sqlalchemy import text

    from app.db import SessionLocal

    case_id = _filed_case_with_evidence(client)
    with SessionLocal() as db:
        row = db.execute(
            text("SELECT id, details FROM audit_logs WHERE case_id = :cid ORDER BY timestamp_utc LIMIT 1"),
            {"cid": case_id},
        ).first()
        assert row is not None, "a filed case must leave an audit row"
        audit_id, original = row[0], row[1]
        db.execute(text("UPDATE audit_logs SET details = 'rewritten after the fact' WHERE id = :id"), {"id": audit_id})
        db.commit()
    try:
        res = client.post(
            "/api/report/sec63-pdf",
            json={"case_id": case_id},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res.status_code == 409, res.text
        assert "does not verify" in res.json()["detail"].lower()
    finally:
        with SessionLocal() as db:
            db.execute(text("UPDATE audit_logs SET details = :details WHERE id = :id"), {"details": original, "id": audit_id})
            db.commit()
    ok = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id},
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert ok.status_code == 200, ok.text


def test_an_unscored_node_is_printed_as_unscored(client, officer_token):
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Unscored Node",
            "mobile": "9000000002",
            "email": "unscored@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "unscored fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "unscored@upi",
            "suspect_wallet": "TUNSCOREDWALLET000000000000000000",
            "amount_inr": 1000,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    case_id = body["case_id"]
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={"client_sha256": hashlib.sha256(EVIDENCE).hexdigest(), "upload_token": body["upload_token"]},
    )
    assert uploaded.status_code == 200, uploaded.text
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "target_wallet": "SUSPECT_WALLET"},
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert res.status_code == 200, res.text
    assert b"UNSCORED" in res.content
    assert b"0/100 (LOW)" not in res.content


def test_certificate_names_the_signed_in_account_and_tool_version(client, officer_token):
    case_id = _filed_case_with_evidence(client)
    headers = {"Authorization": f"Bearer {officer_token}"}
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "lab_case_number": "LAB-2026-77", "examiner_registration": "REG-42"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert b"Digital Forensics Examiner, Cybernautics Lab" not in res.content
    assert b"Examiner: Admin User" in res.content
    assert b"Q-Netra Enterprise 1.0.0" in res.content
    assert b"Lab case number: LAB-2026-77" in res.content
    assert b"Examiner registration: REG-42" in res.content
    # The disclaimer comes before the declarations, not after the signatures.
    assert res.content.index(b"MANDATORY DISCLAIMER") < res.content.index(b"PART A")


def test_sec63_refuses_unknown_case(client, officer_token):
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": "CYB-2026-NOPE"},
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert res.status_code == 404


def test_sec63_refuses_a_case_with_no_evidence(client, officer_token):
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "No Evidence",
            "mobile": "9000000001",
            "email": "noevidence@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "none",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "none@upi",
            "amount_inr": 500,
        },
    )
    assert created.status_code == 200
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": created.json()["case_id"]},
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert res.status_code == 409


def test_sec63_refuses_when_the_stored_blob_was_altered(client, officer_token):
    from app.db import EVIDENCE_DIR, SessionLocal
    from app.models import EvidenceFile

    case_id = _filed_case_with_evidence(client)
    with SessionLocal() as db:
        row = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).first()
        assert row is not None
        stored = str(row.storage_path or "")
        assert stored
        path = Path(stored)
    original = path.read_bytes()
    try:
        path.chmod(0o666)
        path.write_bytes(b"altered after capture")
        res = client.post(
            "/api/report/sec63-pdf",
            json={"case_id": case_id},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res.status_code == 409
        assert "mismatch" in res.json()["detail"].lower()
    finally:
        path.write_bytes(original)
        path.chmod(0o444)
    assert EVIDENCE_DIR.exists()
    assert os.stat(path).st_size == len(EVIDENCE)


def test_missing_blob_gives_a_clear_message_not_a_raw_code(client, officer_token):
    """A blob lost from disk (free-tier restart) must explain itself in plain words."""
    from app.db import SessionLocal
    from app.models import EvidenceFile

    case_id = _filed_case_with_evidence(client)
    headers = {"Authorization": f"Bearer {officer_token}"}
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    evidence = trail["evidence"]
    assert evidence, "the filed case must expose its evidence row"
    evidence_id = evidence[0]["id"]
    with SessionLocal() as db:
        row = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).first()
        assert row is not None
        path = Path(str(row.storage_path))
    backup = path.with_suffix(path.suffix + ".missing-test")
    path.rename(backup)
    try:
        download = client.get(f"/api/v1/cases/{case_id}/evidence/{evidence_id}/download", headers=headers)
        assert download.status_code == 409
        assert "missing from the server disk" in download.json()["detail"]
        export = client.post("/api/report/sec63-pdf", json={"case_id": case_id}, headers=headers)
        assert export.status_code == 409
        assert "missing from the server disk" in export.json()["detail"]
    finally:
        backup.rename(path)


def test_certificate_states_what_was_not_verified(client, officer_token):
    """The dossier must not imply the server verified caller-supplied labels or the graph snapshot."""
    case_id = _filed_case_with_evidence(client)
    headers = {"Authorization": f"Bearer {officer_token}"}
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "target_wallet": "VICTIM", "io_name": "Label Only"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert b"ANNEXURE V - VERIFICATION RECORD" in res.content
    assert b"VERIFIED: " in res.content
    assert b"NOT VERIFIED: the identity, authority or signature of the IO and examiner" in res.content
    assert b"caller-supplied" in res.content
    # On-device hashing proves integrity after upload, not that the victim's claim is true.
    assert b"claimed by victim" in res.content
    assert b"Hashing proves the file did not change after upload" in res.content
    # P17-F01: no caller image and no Annexure II snapshot section.
    assert b"Annexure II" not in res.content
    assert b"fund-flow graph snapshot" not in res.content


def test_caller_graph_snapshot_is_never_embedded(client, officer_token):
    """P17-F01: a caller-supplied PNG cannot become Annexure II."""
    import base64

    case_id = _filed_case_with_evidence(client)
    headers = {"Authorization": f"Bearer {officer_token}"}
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"caller-image-bytes").decode()
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "graph_snapshot_base64": png},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert b"Annexure II" not in res.content
    assert b"caller-image-bytes" not in res.content
    assert b"Graph snapshot could not be embedded" not in res.content


def test_a_tampered_anchor_row_blocks_the_sec63_export(client, officer_token):
    from sqlalchemy import text

    from app.db import SessionLocal

    case_id = _filed_case_with_evidence(client)
    with SessionLocal() as db:
        row = db.execute(text("SELECT sequence, hmac FROM chain_anchors ORDER BY sequence LIMIT 1")).first()
        assert row is not None
        sequence, original = row[0], row[1]
        db.execute(text("UPDATE chain_anchors SET hmac = 'rewritten' WHERE sequence = :seq"), {"seq": sequence})
        db.commit()
    try:
        res = client.post(
            "/api/report/sec63-pdf",
            json={"case_id": case_id},
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res.status_code == 409, res.text
        assert "anchor" in res.json()["detail"].lower()
    finally:
        with SessionLocal() as db:
            db.execute(text("UPDATE chain_anchors SET hmac = :hmac WHERE sequence = :seq"), {"hmac": original, "seq": sequence})
            db.commit()
