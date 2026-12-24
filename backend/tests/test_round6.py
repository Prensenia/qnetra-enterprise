"""Hunter round 3: a Neo4j hop answer stays linked to its case, and images have health checks."""

from pathlib import Path

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

BACKEND = Path(__file__).resolve().parents[1]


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


def test_neo4j_hop_answer_audits_the_case_it_came_from(client, admin_headers, monkeypatch):
    from app.db import SessionLocal
    from app.models import AuditLogRow
    from app.routers import forensics

    wallet = "0xA7F367e92d11b890"
    monkeypatch.setattr(forensics, "USE_NEO4J", True)
    monkeypatch.setattr(forensics, "_driver", object())
    monkeypatch.setattr(forensics, "neo4j_available", lambda: True)
    monkeypatch.setattr(forensics, "_neo4j_hops", lambda driver, wallet_id: {"nodes": [], "edges": [], "source": "neo4j"})

    res = client.get(f"/api/hops/{wallet}", headers=admin_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "neo4j"
    assert body["case_id"] == "CP-CYBER-2026-001"
    with SessionLocal() as session:
        row = (
            session.query(AuditLogRow)
            .filter(AuditLogRow.action == "READ_HOPS", AuditLogRow.details.like(f"wallet={wallet}%"))
            .order_by(AuditLogRow.timestamp_utc.desc(), AuditLogRow.id.desc())
            .first()
        )
        assert row is not None
        assert row.case_id == "CP-CYBER-2026-001"


def test_dockerfiles_declare_a_healthcheck():
    # Trivy DS-0026: both images need their own HEALTHCHECK instruction.
    backend = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    frontend = (BACKEND.parent / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "\nHEALTHCHECK " in backend
    assert "\nHEALTHCHECK " in frontend
