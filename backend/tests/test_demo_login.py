"""Demo sign-in: runtime switch, mock-only accounts, no admin access.

The demo route signs in dedicated mock accounts only. Real staff/admin accounts
keep using the real login path, and the mode switch lives in Postgres so an
operator can change it without a Render env change.
"""

import pytest

pytest.importorskip("httpx")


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
def _clear_demo_throttle():
    from app.routers import auth as auth_router

    auth_router._DEMO_HITS.clear()
    yield
    auth_router._DEMO_HITS.clear()


def test_demo_mode_reports_enabled_by_default(client):
    res = client.get("/api/v1/auth/demo-mode")
    assert res.status_code == 200
    assert res.json()["enabled"] is True


def test_demo_login_signs_in_a_mock_citizen(client):
    res = client.post("/api/v1/auth/demo-login", json={"email": "victim.demo@citizen.in"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["role"] == "Citizen"
    assert body["access_token"]


def test_demo_officer_has_no_admin_access(client):
    res = client.post("/api/v1/auth/demo-login", json={"email": "demo.officer@demo.qnetra.in"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["role"] == "Demo Officer"
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    denied = client.get("/api/v1/settings/api-keys", headers=headers)
    assert denied.status_code == 403


@pytest.mark.parametrize("email", ["admin@cybernautics.in", "auditor@cybernautics.in", "real.user@example.in"])
def test_demo_login_refuses_real_accounts(client, email):
    res = client.post("/api/v1/auth/demo-login", json={"email": email})
    assert res.status_code == 403
    assert "demo accounts only" in res.json()["detail"]


def test_admin_switch_turns_demo_login_off_and_on(client, monkeypatch):
    from app import db

    monkeypatch.setattr(db, "APP_ENV", "production")
    monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)

    login = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    try:
        off = client.put("/api/v1/auth/demo-mode", json={"enabled": False}, headers=headers)
        assert off.status_code == 200, off.text
        assert off.json()["enabled"] is False
        assert client.get("/api/v1/auth/demo-mode").json()["enabled"] is False
        blocked = client.post("/api/v1/auth/demo-login", json={"email": "victim.demo@citizen.in"})
        assert blocked.status_code == 403
    finally:
        on = client.put("/api/v1/auth/demo-mode", json={"enabled": True}, headers=headers)
        assert on.status_code == 200, on.text
        assert on.json()["enabled"] is True
    assert client.post("/api/v1/auth/demo-login", json={"email": "victim.demo@citizen.in"}).status_code == 200


def test_demo_account_cannot_flip_the_switch(client):
    res = client.post("/api/v1/auth/demo-login", json={"email": "demo.officer@demo.qnetra.in"})
    assert res.status_code == 200, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    denied = client.put("/api/v1/auth/demo-mode", json={"enabled": False}, headers=headers)
    assert denied.status_code == 403
