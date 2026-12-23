"""Chain key BYOK routes: encrypted at rest, masked in responses, audited."""

import os
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")
pytest.importorskip("cryptography")


@pytest.fixture(scope="module")
def client():
    os.environ.setdefault("CREDENTIAL_ENCRYPTION_KEY", "chain-key-test-passphrase-" + uuid.uuid4().hex)
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:  # database down, migrations failed
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def admin_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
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


def _clean(client):
    from app.db import SessionLocal
    from app.models import ChainKeyRow

    with SessionLocal() as session:
        session.query(ChainKeyRow).delete()
        session.commit()


@pytest.fixture(autouse=True)
def _no_env_keys(monkeypatch):
    for name in ("ETHERSCAN_API_KEY", "TRONGRID_API_KEY", "BITQUERY_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    yield


def test_citizen_cannot_read_or_change_chain_keys(client, citizen_token):
    assert client.get("/api/v1/settings/chain-keys", headers=_headers(citizen_token)).status_code == 403
    saved = client.put("/api/v1/settings/chain-keys/etherscan", json={"api_key": "abcdefgh1234"}, headers=_headers(citizen_token))
    assert saved.status_code == 403


def test_save_masks_and_encrypts_then_delete_turns_it_off(client, admin_token):
    _clean(client)
    raw = "etherscan-test-" + uuid.uuid4().hex
    headers = _headers(admin_token)

    saved = client.put("/api/v1/settings/chain-keys/etherscan", json={"api_key": raw}, headers=headers)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["configured"] is True
    assert body["source"] == "stored"
    assert body["masked_hint"] == f"****{raw[-4:]}"
    assert raw not in saved.text

    from app.credentials import decrypt_key
    from app.db import SessionLocal
    from app.models import ChainKeyRow

    with SessionLocal() as session:
        row = session.query(ChainKeyRow).filter(ChainKeyRow.provider == "etherscan").one()
        assert row.encrypted_key != raw
        assert raw not in row.encrypted_key
        assert decrypt_key(row.encrypted_key) == raw

    listed = client.get("/api/v1/settings/chain-keys", headers=headers)
    assert listed.status_code == 200, listed.text
    assert raw not in listed.text
    for provider in listed.json()["providers"]:
        assert set(provider).isdisjoint({"api_key", "key", "raw_key", "encrypted_key"})

    from sqlalchemy import text
    from app.db import SessionLocal as S2

    with S2() as session:
        details = [
            row[0] or ""
            for row in session.execute(
                text("SELECT details FROM audit_logs WHERE action IN ('CHAIN_KEY_SAVED','CHAIN_KEY_ROTATED','CHAIN_KEY_DELETED')")
            ).all()
        ]
    assert any("CHAIN_KEY" in str(d) or "provider=etherscan" in str(d) for d in details)
    assert all(raw not in str(d) for d in details)

    removed = client.delete("/api/v1/settings/chain-keys/etherscan", headers=headers)
    assert removed.status_code == 200, removed.text
    after = client.get("/api/v1/settings/chain-keys", headers=headers).json()
    etherscan = next(p for p in after["providers"] if p["provider"] == "etherscan")
    assert etherscan["configured"] is False
    assert etherscan["source"] == "none"


def test_unknown_provider_and_short_key_are_rejected(client, admin_token):
    headers = _headers(admin_token)
    assert client.put("/api/v1/settings/chain-keys/unknown", json={"api_key": "abcdefgh1234"}, headers=headers).status_code == 404
    assert client.put("/api/v1/settings/chain-keys/tron", json={"api_key": "short"}, headers=headers).status_code in {400, 404}
    short = client.put("/api/v1/settings/chain-keys/etherscan", json={"api_key": "short"}, headers=headers)
    assert short.status_code == 400


def test_saving_without_cipher_key_is_a_clean_503(client, admin_token, monkeypatch):
    monkeypatch.delenv("CREDENTIAL_ENCRYPTION_KEY", raising=False)
    res = client.put("/api/v1/settings/chain-keys/etherscan", json={"api_key": "abcdefgh1234"}, headers=_headers(admin_token))
    assert res.status_code == 503, res.text
    assert "CREDENTIAL_ENCRYPTION_KEY" in res.json()["detail"]


def test_onchain_transfers_route_is_off_without_a_key(client, admin_token):
    _clean(client)
    res = client.get("/api/v1/onchain/address/0xabc123/transfers?chain=bitquery", headers=_headers(admin_token))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is False
    assert body["error"] == "no_key"
    assert body["transfers"] == []


def test_onchain_transfers_route_returns_mocked_adapter_result(client, admin_token, monkeypatch):
    from app.routers import onchain

    def fake_fetch(address, chain="ethereum", limit=25):
        return {
            "provider": "etherscan",
            "chain": chain,
            "address": address,
            "available": True,
            "cached": False,
            "transfers": [{"tx_hash": "0x1", "amount": 5.0}],
            "count": 1,
            "error": "",
            "detail": "1 transfer(s) returned by etherscan",
            "key_source": "stored",
        }

    monkeypatch.setattr(onchain, "fetch_address_transfers", fake_fetch)
    res = client.get("/api/v1/onchain/address/0xabc123/transfers?chain=ethereum", headers=_headers(admin_token))
    assert res.status_code == 200, res.text
    assert res.json()["available"] is True
    assert res.json()["transfers"][0]["tx_hash"] == "0x1"

    from sqlalchemy import text
    from app.db import SessionLocal

    with SessionLocal() as session:
        count = session.execute(text("SELECT COUNT(*) FROM audit_logs WHERE action = 'ONCHAIN_FETCH'")).scalar_one()
    assert count >= 1


def test_onchain_transfers_rejects_unsupported_chain(client, admin_token):
    res = client.get("/api/v1/onchain/address/0xabc123/transfers?chain=dogecoin", headers=_headers(admin_token))
    assert res.status_code == 400
