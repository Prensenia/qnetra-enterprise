"""P13-F01: digest_scheme is pinned in the database and /audit-trail uses anchors."""

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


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
def token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def _ensure_audit_row(client, token) -> str:
    res = client.get("/api/v1/cases/CP-CYBER-2026-001/audit-trail", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text
    return str(res.json()["case_id"])


def test_digest_scheme_demotion_is_blocked_by_the_database(client, token):
    """A database writer cannot demote a keyed audit row to the unkeyed scheme."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from app.db import SessionLocal

    _ensure_audit_row(client, token)
    with SessionLocal() as db:
        row = db.execute(text("SELECT id FROM audit_logs WHERE digest_scheme = 'hmac' LIMIT 1")).first()
        assert row is not None, "an hmac audit row is required"
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE audit_logs SET digest_scheme = 'sha256' WHERE id = :id"), {"id": row[0]})
            db.commit()
        db.rollback()
    with SessionLocal() as db:
        scheme = db.execute(text("SELECT digest_scheme FROM audit_logs WHERE id = :id"), {"id": row[0]}).scalar_one()
    assert scheme == "hmac"


def test_audit_trail_reports_not_verified_when_an_anchor_is_missing(client, token):
    """A missing anchor must make chain_verified false, not a browser-only check."""
    from sqlalchemy import text

    from app.db import SessionLocal

    _ensure_audit_row(client, token)
    with SessionLocal() as db:
        anchor = (
            db.execute(
                text(
                    "SELECT sequence, case_id, hmac, previous_hmac, timestamp_utc, audit_id " "FROM chain_anchors ORDER BY sequence LIMIT 1"
                )
            )
            .mappings()
            .first()
        )
        assert anchor is not None
        original = dict(anchor)
        db.execute(text("DELETE FROM chain_anchors WHERE sequence = :seq"), {"seq": original["sequence"]})
        db.commit()
    try:
        res = client.get(
            "/api/v1/cases/CP-CYBER-2026-001/audit-trail",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["anchors_verified"] is False
        assert body["chain_verified"] is False
    finally:
        with SessionLocal() as db:
            db.execute(
                text(
                    "INSERT INTO chain_anchors (sequence, case_id, hmac, previous_hmac, timestamp_utc, audit_id) "
                    "VALUES (:sequence, :case_id, :hmac, :previous_hmac, :timestamp_utc, :audit_id) "
                    "ON CONFLICT (sequence) DO NOTHING"
                ),
                original,
            )
            db.commit()
    ok = client.get("/api/v1/cases/CP-CYBER-2026-001/audit-trail", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["chain_verified"] is True
