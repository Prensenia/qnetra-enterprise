"""A case write, its evidence row and its audit row either all land or none do.

The failure is forced at the audit insert, which is the last step: if the case
and the evidence row were committed separately they would still be there.
"""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import select  # noqa: E402

from app import db  # noqa: E402
from app.models import CaseRow, ChainAnchor, EvidenceFile, GeneratedReport  # noqa: E402

pytestmark = pytest.mark.skipif(not db.ping()[0], reason="Postgres is not running")


def _case(case_id: str) -> dict:
    return {"case_id": case_id, "title": "atomicity", "nodes": [], "edges": [], "total_inr": 0}


def _evidence(case_id: str) -> EvidenceFile:
    return EvidenceFile(
        id=str(uuid.uuid4()),
        case_id=case_id,
        filename="a.csv",
        file_type="text/csv",
        client_sha256="a" * 64,
        server_sha256="a" * 64,
        storage_path="test",
        size_bytes=1,
        uploaded_by="test@example.invalid",
        uploaded_at_ist="2026-12-12T00:00:00Z",
    )


def _audit(case_id: str) -> dict:
    return {
        "case_id": case_id,
        "user_email": "test@example.invalid",
        "role": "Auditor",
        "action": "TEST_ATOMICITY",
        "details": "forced failure",
        "client_ip": "127.0.0.1",
    }


def test_failed_audit_leaves_no_case_or_evidence(monkeypatch):
    case_id = "ATOMIC-" + uuid.uuid4().hex[:10]

    def boom(*args, **_kwargs):
        raise RuntimeError("audit insert failed")

    monkeypatch.setattr(db, "append_audit_row", boom)
    with pytest.raises(RuntimeError):
        db.commit_case_event(case=_case(case_id), evidence=_evidence(case_id), audit=_audit(case_id))
    monkeypatch.undo()

    with db.SessionLocal() as session:
        assert session.get(CaseRow, case_id) is None
        assert session.scalars(select(EvidenceFile).where(EvidenceFile.case_id == case_id)).first() is None


def test_failed_report_audit_leaves_no_report_row(monkeypatch):
    report_id = "RPT-ATOMIC-" + uuid.uuid4().hex[:10]
    report = GeneratedReport(
        report_id=report_id,
        case_id="ATOMIC-REPORT",
        pdf_sha256="b" * 64,
        generated_by="test@example.invalid",
        is_demo=False,
        generated_at_ist="2026-12-12T00:00:00Z",
    )

    def boom(*args, **_kwargs):
        raise RuntimeError("audit insert failed")

    monkeypatch.setattr(db, "append_audit_row", boom)
    with pytest.raises(RuntimeError):
        db.commit_report_event(report, audit=_audit("ATOMIC-REPORT"))
    monkeypatch.undo()

    with db.SessionLocal() as session:
        assert session.get(GeneratedReport, report_id) is None


def test_committed_event_has_one_anchor_per_audit_row():
    case_id = "ANCHOR-" + uuid.uuid4().hex[:10]
    entry = db.commit_case_event(case=_case(case_id), evidence=_evidence(case_id), audit=_audit(case_id))
    assert entry is not None

    with db.SessionLocal() as session:
        anchors = session.scalars(select(ChainAnchor).where(ChainAnchor.audit_id == entry["id"])).all()
    assert len(anchors) == 1
    assert anchors[0].hmac == entry["payload_sha256"]
    assert anchors[0].previous_hmac == entry["prev_hash"]
