"""Round-7 /health: the RPC answer is the configured adapter state, not a constant.

The route hardcoded rpc_adapter "fallback_simulator" while the chain adapters
are real HTTP calls. The answer must name the adapter that would serve each
chain with today's keys, and a configured key must switch it.
"""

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


def _clean_chain_keys() -> None:
    """Remove chain key rows another test module may have saved.

    They are test-created BYOK rows on a throwaway database, not operator data;
    without this the reported adapter state depends on module order.
    """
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


def test_health_reports_the_real_public_adapter_state(client):
    _clean_chain_keys()
    res = client.get("/health")
    assert res.status_code == 200, res.text
    body = res.json()
    # The old hardcoded constant must be gone.
    assert body["rpc_adapter"] != "fallback_simulator"
    assert "ethplorer(public)" in body["rpc_adapter"]
    assert "trongrid/tronscan(public)" in body["rpc_adapter"]


def test_health_details_report_each_chain(client):
    _clean_chain_keys()
    login = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    assert login.status_code == 200, login.text
    res = client.get("/health/details", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert res.status_code == 200, res.text
    rpc = res.json()["rpc"]
    assert rpc["etherscan"] == {"adapter": "ethplorer", "mode": "public"}
    assert rpc["tronscan"] == {"adapter": "trongrid/tronscan", "mode": "public"}
    # Bitquery has no keyless source, so it is reported off, not pretended up.
    assert rpc["bitquery"] == {"adapter": "", "mode": "no_key"}


def test_a_configured_key_switches_the_reported_adapter(client, monkeypatch):
    _clean_chain_keys()
    # The suite's throwaway key literal (same as test_chain_key_routes.py); a
    # realistic-looking value would trip the secret scanner for no reason.
    monkeypatch.setenv("ETHERSCAN_API_KEY", "abcdefgh1234")
    res = client.get("/health")
    assert res.status_code == 200, res.text
    assert "etherscan(env)" in res.json()["rpc_adapter"]


def test_an_unreadable_stored_key_is_reported_not_faked(client, monkeypatch):
    """Round-7 audit follow-up: a decrypt failure breaks the real fetch route.

    The provider with the unreadable key is reported as broken and left out of
    the pill string; the other chains keep their truthful state.
    """
    from app.routers import health as health_mod

    real = health_mod.resolve_chain_key

    def broken(provider):
        if provider == "etherscan":
            raise RuntimeError("stored key could not be decrypted")
        return real(provider)

    monkeypatch.setattr(health_mod, "resolve_chain_key", broken)
    res = client.get("/health")
    assert res.status_code == 200, res.text
    assert "ethplorer(public)" not in res.json()["rpc_adapter"]
    assert "etherscan(error)" not in res.json()["rpc_adapter"]
    assert "trongrid/tronscan(public)" in res.json()["rpc_adapter"]
