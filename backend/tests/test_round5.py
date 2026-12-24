"""Problem-hunter round 5: seed secrets, Neo4j status, CSV amounts and ingest atomicity."""

import hashlib
import inspect
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

CASE_BODY = {
    "complainant_name": "Round Five",
    "mobile": "9000000015",
    "email": "round.five@citizen.in",
    "city": "Chandigarh",
    "scam_type": "UPI fraud",
    "narrative": "round five fixture",
    "incident_time": "2026-12-12T10:00:00+05:30",
    "victim_bank": "SBI",
    "victim_upi": "round.five@upi",
    "amount_inr": 100,
}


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
def admin_headers(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed account unavailable: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_seed_neo4j_requires_a_password_and_splits_schema_from_writes(monkeypatch):
    import seed_neo4j

    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="NEO4J_PASSWORD"):
        seed_neo4j._password()
    # Neo4j 5 refuses a write after a schema change in one transaction, so the
    # constraint statements must stay in their own function/transaction.
    assert "CREATE CONSTRAINT" in inspect.getsource(seed_neo4j.seed_constraints)
    assert "CREATE CONSTRAINT" not in inspect.getsource(seed_neo4j.seed)


def test_health_reports_graph_enabled_when_neo4j_is_configured(client, monkeypatch):
    from app.routers import health as health_mod

    monkeypatch.setattr(health_mod, "USE_NEO4J", False)
    assert health_mod._graph_check() == {"enabled": False, "status": "optional"}
    monkeypatch.setattr(health_mod, "USE_NEO4J", True)
    monkeypatch.setattr(health_mod, "neo4j_available", lambda: True)
    assert health_mod._graph_check() == {"enabled": True, "status": "ok"}
    res = client.get("/health")
    assert res.status_code == 200, res.text
    assert res.json()["graph"] == {"enabled": True, "status": "ok"}
    monkeypatch.setattr(health_mod, "neo4j_available", lambda: False)
    assert health_mod._graph_check() == {"enabled": True, "status": "unreachable"}
    # The optional graph must not fail the required health checks.
    assert client.get("/health").status_code == 200


def test_citizen_inline_evidence_refuses_negative_and_non_finite_amounts(client):
    from app import ratelimit
    from app.db import SessionLocal
    from app.models import CaseRow

    ratelimit.reset()
    with SessionLocal() as session:
        before = session.query(CaseRow).count()
    header = "source_id,target_id,amount,asset\nA,B,{},INR"
    for raw in ("-50", "NaN", "Infinity", "abc"):
        res = client.post(
            "/api/v1/citizen/cases",
            json={**CASE_BODY, "narrative": "bad inline amount", "evidence_contents": [header.format(raw)]},
        )
        assert res.status_code == 400, (raw, res.status_code, res.text)
        assert "amount" in res.json()["detail"].lower()
    with SessionLocal() as session:
        assert session.query(CaseRow).count() == before


def test_ingest_batch_refuses_negative_and_non_finite_amounts(client, admin_headers):
    from app.db import SessionLocal, get_case
    from app.models import CaseRow, EvidenceFile
    from app.store import CASES, save_case

    case_id = f"TEST-INGEST-AMT-{uuid.uuid4().hex[:8]}"
    save_case({"case_id": case_id, "title": "Ingest Amount Fixture", "total_inr": 100, "nodes": [], "edges": []})
    try:
        for raw in ("-5", "NaN", "Infinity"):
            body = f"source_id,target_id,amount,asset\nSRC_{raw},TGT,{raw},INR\n".encode()
            res = client.post(
                "/api/v1/ingest/batch",
                headers=admin_headers,
                files={"file": ("bad.csv", io.BytesIO(body), "text/csv")},
                data={"case_id": case_id, "client_sha256": hashlib.sha256(body).hexdigest()},
            )
            assert res.status_code == 400, (raw, res.status_code, res.text)
            assert "amount" in res.json()["detail"].lower()
        case = get_case(case_id) or {}
        assert case.get("edges") == []
        assert case.get("nodes") == []
        with SessionLocal() as session:
            assert session.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() == 0
    finally:
        with SessionLocal() as session:
            session.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            session.commit()
        CASES.pop(case_id, None)


def test_ingest_batch_capacity_refusal_leaves_no_evidence_row_or_audit_row(client, admin_headers):
    from app.db import SessionLocal
    from app.models import AuditLogRow, CaseRow, EvidenceFile
    from app.store import CASES, save_case

    case_id = f"TEST-INGEST-CAP-{uuid.uuid4().hex[:8]}"
    nodes = [{"id": f"EXISTING_{i}", "type": "BankAccount", "label": f"Existing {i}"} for i in range(2000)]
    save_case({"case_id": case_id, "title": "Capacity Fixture", "total_inr": 0, "nodes": nodes, "edges": []})
    try:
        body = b"source_id,target_id,amount,asset\nNEW_A,NEW_B,10,INR\n"
        res = client.post(
            "/api/v1/ingest/batch",
            headers=admin_headers,
            files={"file": ("over.csv", io.BytesIO(body), "text/csv")},
            data={"case_id": case_id, "client_sha256": hashlib.sha256(body).hexdigest()},
        )
        assert res.status_code == 413, res.text
        with SessionLocal() as session:
            assert session.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).count() == 0
            assert session.query(AuditLogRow).filter(AuditLogRow.case_id == case_id, AuditLogRow.action == "INGEST_BATCH").count() == 0
    finally:
        with SessionLocal() as session:
            session.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            session.commit()
        CASES.pop(case_id, None)
