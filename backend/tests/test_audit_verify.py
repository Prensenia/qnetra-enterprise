"""Audit chain verification: the anchor table catches an edit the chain alone can miss.

Includes route tests for ``backend/app/routers/audit_verify.py``.
"""

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app.audit import GENESIS, verify_anchors  # noqa: E402


def _entry(i, prev, hmac):
    return {
        "id": f"id-{i}",
        "case_id": "CASE-1",
        "payload_sha256": hmac,
        "prev_hash": prev,
        "timestamp_utc": f"2026-12-15T10:00:0{i}Z",
    }


def _anchor(i, prev, hmac, entry):
    return {
        "sequence": i,
        "case_id": entry["case_id"],
        "hmac": hmac,
        "previous_hmac": prev,
        "timestamp_utc": entry["timestamp_utc"],
        "audit_id": entry["id"],
    }


def _sample():
    e1 = _entry(1, GENESIS, "h1")
    e2 = _entry(2, "h1", "h2")
    anchors = [_anchor(1, GENESIS, "h1", e1), _anchor(2, "h1", "h2", e2)]
    return [e1, e2], anchors


def test_matching_chain_and_anchors_verify():
    entries, anchors = _sample()
    assert verify_anchors(anchors, entries) == (True, None, 2)


def test_a_rewritten_entry_without_its_anchor_fails():
    entries, anchors = _sample()
    entries[1]["payload_sha256"] = "hacked"
    ok, first_bad, _ = verify_anchors(anchors, entries)
    assert ok is False
    assert first_bad == 2


def test_a_missing_anchor_fails():
    entries, anchors = _sample()
    ok, first_bad, _ = verify_anchors(anchors[:1], entries)
    assert ok is False
    assert first_bad == 2


def test_a_broken_anchor_chain_fails():
    entries, anchors = _sample()
    anchors[1]["previous_hmac"] = "wrong"
    ok, first_bad, _ = verify_anchors(anchors, entries)
    assert ok is False
    assert first_bad == 2


def test_an_unanchored_legacy_prefix_is_allowed_and_counted():
    e1 = _entry(1, GENESIS, "h1")
    e2 = _entry(2, "h1", "h2")
    e3 = _entry(3, "h2", "h3")
    anchors = [_anchor(1, "h1", "h2", e2), _anchor(2, "h2", "h3", e3)]
    ok, first_bad, checked = verify_anchors(anchors, [e1, e2, e3])
    assert ok is True
    assert first_bad is None
    assert checked == 2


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


def test_verify_route_reports_good_chain(client, token):
    # A fresh CI database has no audit rows yet; one trail read writes the first row.
    seed = client.get("/api/v1/cases/CP-CYBER-2026-001/audit-trail", headers={"Authorization": f"Bearer {token}"})
    assert seed.status_code == 200, seed.text
    res = client.get("/api/v1/audit/verify", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["verified"] is True
    assert body["chain_verified"] is True
    assert body["anchors_verified"] is True
    assert body["rows"] >= 1
    assert body["first_bad_index"] is None


def test_verify_route_detects_a_tampered_row_and_recovers_after_restore(client, token):
    from sqlalchemy import text

    from app.db import SessionLocal

    with SessionLocal() as db:
        row = db.execute(text("SELECT id, details FROM audit_logs ORDER BY timestamp_utc LIMIT 1")).first()
        assert row is not None
        audit_id, original = row[0], row[1]
        db.execute(text("UPDATE audit_logs SET details = 'rewritten after the fact' WHERE id = :id"), {"id": audit_id})
        db.commit()
    try:
        res = client.get("/api/v1/audit/verify", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["verified"] is False
        assert body["chain_verified"] is False
        assert body["first_bad_index"] is not None
    finally:
        with SessionLocal() as db:
            db.execute(text("UPDATE audit_logs SET details = :details WHERE id = :id"), {"details": original, "id": audit_id})
            db.commit()
    ok = client.get("/api/v1/audit/verify", headers={"Authorization": f"Bearer {token}"}).json()
    assert ok["verified"] is True


def test_verify_route_survives_an_audit_append_between_the_two_reads(client, monkeypatch):
    """A row committed between the ledger read and the anchor read must not fail the check.

    The writer commits the row and its anchor together under the chain lock. The
    verifier used to read the two tables in two sessions, so a write that landed
    between them made the anchor count one ahead of the ledger and the route
    reported the chain as not verified. The session wrapper commits a legitimate
    row the first time any read session closes: with two sessions that row lands
    between the reads (fails before the fix); with one snapshot session it lands
    after both reads (passes).
    """
    from app import db as db_module
    from app.auth import require_staff
    from app.main import app

    real_session_local = db_module.SessionLocal
    injected = {"done": False}

    class RacingSession:
        """Session wrapper that appends one audit row after the first session ends."""

        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            return self._inner.__enter__()

        def __exit__(self, *exc):
            result = self._inner.__exit__(*exc)
            if not injected["done"]:
                injected["done"] = True
                with real_session_local() as writer:
                    db_module.append_audit_row(
                        writer,
                        "*",
                        "test@example.invalid",
                        "Auditor",
                        "TEST_SNAPSHOT_RACE",
                        "row written between the ledger read and the anchor read",
                    )
                    writer.commit()
            return result

    monkeypatch.setattr(db_module, "SessionLocal", lambda: RacingSession(real_session_local()))
    # The route's auth is not what this test checks; a fixed staff caller keeps
    # it independent of seeded account passwords.
    app.dependency_overrides[require_staff] = lambda: {"email": "test@example.invalid", "role": "Auditor"}
    try:
        res = client.get("/api/v1/audit/verify")
    finally:
        app.dependency_overrides.pop(require_staff, None)
        monkeypatch.undo()
    assert res.status_code == 200, res.text
    body = res.json()
    assert injected["done"] is True
    assert body["verified"] is True
    assert body["chain_verified"] is True
    assert body["anchors_verified"] is True
    assert body["unanchored_rows"] == 0


def test_verify_route_needs_staff(client):
    assert client.get("/api/v1/audit/verify").status_code == 401
    login = client.post("/api/v1/auth/login", json={"email": "victim.demo@citizen.in", "password": "Citizen@123"})
    if login.status_code == 200:
        res = client.get("/api/v1/audit/verify", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
        assert res.status_code == 403


def test_verify_route_rejects_bad_input(client):
    # A malformed bearer token is refused, and the read-only route rejects POST.
    bad_token = client.get("/api/v1/audit/verify", headers={"Authorization": "Bearer not-a-token"})
    assert bad_token.status_code == 401
    assert client.post("/api/v1/audit/verify").status_code == 405


def test_verify_route_requires_staff_and_returns_chain_counts():
    """The route refuses anonymous callers and returns real verification counts."""
    pytest.importorskip("httpx")
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:  # database down, migrations failed
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as client:
        assert client.get("/api/v1/audit/verify").status_code == 401
        login = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
        if login.status_code != 200:
            pytest.skip(f"seed officer not available: {login.status_code}")
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        response = client.get("/api/v1/audit/verify", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert isinstance(body["verified"], bool)
        assert isinstance(body["rows"], int)
        assert isinstance(body["anchors_total"], int)
        assert body["checked_at_utc"]
