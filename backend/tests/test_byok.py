"""BYOK: a provider key is encrypted at rest and never returned.

The tests drive the four write routes, then grep every response body for the key
they submitted. They also pin the two switches: saving a key leaves the LLM off,
and disabling a provider refuses calls without deleting the key.
"""

import os
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("cryptography")

from app import ratelimit  # noqa: E402

RAW_KEY = "sk-live-test-" + uuid.uuid4().hex
PROVIDER = "groq"
OWNER = "admin@cybernautics.in"


@pytest.fixture(scope="module")
def client():
    os.environ.setdefault("CREDENTIAL_ENCRYPTION_KEY", "byok-test-passphrase-" + uuid.uuid4().hex)
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:  # database down, migrations failed
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _fresh_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/api/v1/auth/login", json={"email": OWNER, "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


@pytest.fixture(scope="module")
def citizen_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "victim.demo@citizen.in", "password": "Citizen@123"})
    if res.status_code != 200:
        pytest.skip(f"seed citizen not available: {res.status_code}")
    return res.json()["access_token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _clean_rows(client):
    from app.db import SessionLocal
    from app.models import ProviderCredentialRow

    with SessionLocal() as session:
        session.query(ProviderCredentialRow).delete()
        session.commit()


def _save(client, token, raw=RAW_KEY):
    return client.put(f"/api/v1/settings/providers/{PROVIDER}", json={"api_key": raw}, headers=_headers(token))


def _toggle(client, token, enabled: bool):
    return client.put(f"/api/v1/settings/providers/{PROVIDER}/enabled", json={"enabled": enabled}, headers=_headers(token))


def test_save_encrypts_at_rest_and_returns_only_a_mask(client, admin_token):
    _clean_rows(client)
    res = _save(client, admin_token)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["masked_hint"] == f"****{RAW_KEY[-4:]}"
    assert body["configured"] is True
    assert body["enabled"] is False
    assert RAW_KEY not in res.text

    from app.credentials import decrypt_key
    from app.db import SessionLocal
    from app.models import ProviderCredentialRow

    with SessionLocal() as session:
        row = session.query(ProviderCredentialRow).filter(ProviderCredentialRow.provider == PROVIDER).one()
        assert row.encrypted_key != RAW_KEY
        assert RAW_KEY not in row.encrypted_key
        assert decrypt_key(row.encrypted_key) == RAW_KEY
        assert row.masked_hint == f"****{RAW_KEY[-4:]}"
        assert row.enabled is False


def test_the_raw_key_never_appears_in_any_response(client, admin_token):
    bodies = []
    saved = _save(client, admin_token)
    bodies.append(saved.text)
    listed = client.get("/api/v1/settings/providers", headers=_headers(admin_token))
    bodies.append(listed.text)
    rotated = _save(client, admin_token, RAW_KEY + "-rotated")
    bodies.append(rotated.text)
    enabled = _toggle(client, admin_token, True)
    bodies.append(enabled.text)
    disabled = _toggle(client, admin_token, False)
    bodies.append(disabled.text)
    removed = client.delete(f"/api/v1/settings/providers/{PROVIDER}", headers=_headers(admin_token))
    bodies.append(removed.text)
    for text in bodies:
        assert RAW_KEY not in text
        assert RAW_KEY + "-rotated" not in text
    assert listed.status_code == 200, listed.text


def test_saving_a_key_leaves_the_llm_off(client, admin_token, citizen_token, monkeypatch):
    from app.routers import citizen

    calls = []

    def refuse(*args, **_kwargs):
        calls.append(args)
        raise AssertionError("a remote model call went out with the LLM off")

    monkeypatch.setattr(citizen.httpx, "post", refuse)
    _clean_rows(client)
    assert _save(client, admin_token).status_code == 200

    # A key is stored and the provider is enabled, but LLM_ENABLED is false.
    assert _toggle(client, admin_token, True).status_code == 200
    monkeypatch.setattr(citizen, "LLM_ENABLED", False)
    res = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "deterministic_rules"
    assert calls == []


def test_enabled_provider_with_llm_on_reaches_the_call_path(client, admin_token, monkeypatch):
    from app.routers import citizen

    calls = []

    class _FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{"message": {"content": '{"reply": "from the model", "extracted_fields": {}, "suggested_quick_replies": []}'}}]
            }

    # The route calls httpx.post with timeout=; keep that keyword name so the stub accepts it.
    def fake_post(url, headers=None, json=None, timeout=None):
        _ = timeout  # the stub ignores the timeout but must accept the keyword
        calls.append({"url": url, "headers": headers or {}})
        return _FakeResponse()

    _clean_rows(client)
    assert _save(client, admin_token).status_code == 200
    assert _toggle(client, admin_token, True).status_code == 200
    monkeypatch.setattr(citizen.httpx, "post", fake_post)
    monkeypatch.setattr(citizen, "LLM_ENABLED", True)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    res = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "llm"
    assert len(calls) == 1
    assert calls[0]["headers"]["Authorization"] == f"Bearer {RAW_KEY}"


def test_disabling_keeps_the_key_and_refuses_calls(client, admin_token, monkeypatch):
    from app.credentials import enabled_provider_key
    from app.db import SessionLocal
    from app.models import ProviderCredentialRow
    from app.routers import citizen

    assert _toggle(client, admin_token, True).status_code == 200
    disabled = _toggle(client, admin_token, False)
    assert disabled.status_code == 200, disabled.text

    with SessionLocal() as session:
        row = session.query(ProviderCredentialRow).filter(ProviderCredentialRow.provider == PROVIDER).one()
        assert row.encrypted_key
        assert row.enabled is False
        assert row.key_fingerprint
    assert enabled_provider_key() is None

    calls = []
    monkeypatch.setattr(citizen.httpx, "post", lambda *a, **_kwargs: calls.append(a))
    monkeypatch.setattr(citizen, "LLM_ENABLED", True)

    res = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "deterministic_rules"
    assert calls == []


def test_a_citizen_and_an_auditor_cannot_touch_provider_keys(client, citizen_token):
    res = client.get("/api/v1/settings/providers", headers=_headers(citizen_token))
    assert res.status_code == 403, res.text
    bad = client.put(f"/api/v1/settings/providers/{PROVIDER}", json={"api_key": "another-test-key"}, headers=_headers(citizen_token))
    assert bad.status_code == 403, bad.text

    auditor = client.post("/api/v1/auth/login", json={"email": "auditor@cybernautics.in", "password": "Auditor@123"})
    if auditor.status_code == 200:
        token = auditor.json()["access_token"]
        assert client.get("/api/v1/settings/providers", headers=_headers(token)).status_code == 403


def test_saving_a_key_without_the_cipher_key_is_a_clean_503(client, admin_token, monkeypatch):
    """An unset encryption key is a configuration fault, not an unhandled 500."""
    monkeypatch.delenv("CREDENTIAL_ENCRYPTION_KEY", raising=False)
    res = _save(client, admin_token)
    assert res.status_code == 503, res.text
    assert "CREDENTIAL_ENCRYPTION_KEY" in res.json()["detail"]


def test_the_list_never_contains_a_key_field(client, admin_token):
    res = client.get("/api/v1/settings/providers", headers=_headers(admin_token))
    assert res.status_code == 200, res.text
    for provider in res.json()["providers"]:
        assert set(provider).isdisjoint({"api_key", "key", "raw_key", "encrypted_key"})


def test_byok_rows_are_scoped_to_their_owner(client, admin_token):
    """P18-F01: list, enable switch and active key are per owner."""
    from app.credentials import enabled_provider_key
    from app.db import SessionLocal
    from app.models import UserRow
    from app.security import hash_password

    second = f"byok.owner.{uuid.uuid4().hex[:8]}@example.invalid"
    with SessionLocal() as session:
        session.add(
            UserRow(
                email=second,
                password=hash_password("Owner@123"),
                role="Lead Investigator",
                name="Second Owner",
                badge="BADGE-777",
                agency="Cyber Cell Chandigarh",
                email_verified=True,
            )
        )
        session.commit()
    login = client.post("/api/v1/auth/login", json={"email": second, "password": "Owner@123"})
    assert login.status_code == 200, login.text
    second_token = login.json()["access_token"]

    _clean_rows(client)
    admin_groq = RAW_KEY + "-admin-groq"
    second_groq = RAW_KEY + "-second-groq"
    admin_openai = RAW_KEY + "-admin-openai"
    assert _save(client, admin_token, admin_groq).status_code == 200
    assert _toggle(client, admin_token, True).status_code == 200
    assert _save(client, second_token, second_groq).status_code == 200
    second_enabled = client.put(
        f"/api/v1/settings/providers/{PROVIDER}/enabled",
        json={"enabled": True},
        headers=_headers(second_token),
    )
    assert second_enabled.status_code == 200, second_enabled.text

    # Enabling another provider for admin disables only admin's other row.
    openai = client.put("/api/v1/settings/providers/openai", json={"api_key": admin_openai}, headers=_headers(admin_token))
    assert openai.status_code == 200, openai.text
    admin_enabled = client.put(
        "/api/v1/settings/providers/openai/enabled",
        json={"enabled": True},
        headers=_headers(admin_token),
    )
    assert admin_enabled.status_code == 200, admin_enabled.text

    admin_list = client.get("/api/v1/settings/providers", headers=_headers(admin_token)).json()
    admin_views = {row["provider"]: row for row in admin_list["providers"]}
    assert admin_views[PROVIDER]["enabled"] is False
    assert admin_views["openai"]["enabled"] is True
    assert admin_list["active_provider"] == "openai"

    second_list = client.get("/api/v1/settings/providers", headers=_headers(second_token)).json()
    second_views = {row["provider"]: row for row in second_list["providers"]}
    assert second_views[PROVIDER]["enabled"] is True
    assert second_views["openai"]["configured"] is False
    assert second_list["active_provider"] == PROVIDER

    assert enabled_provider_key(OWNER) == ("openai", admin_openai)
    assert enabled_provider_key(second) == ("groq", second_groq)
    # No owner given: the deployment's LLM_KEY_OWNER (seeded admin) is used.
    assert enabled_provider_key() == ("openai", admin_openai)
    _clean_rows(client)
