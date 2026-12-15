"""The dilution route rejects impossible input and returns the formula."""

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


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


def test_valid_dilution_returns_formula_and_tainted_amount(client, token):
    res = client.post(
        "/api/dilution/calculate",
        json={"initial_taint_ratio": 0.6, "hops": [{"wallet_address": "A", "pre_balance": 400, "received_amount": 600}]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["steps"][0]["new_ratio"] == pytest.approx(0.36)
    assert body["steps"][0]["tainted_amount"] == pytest.approx(360)
    assert "formula" in body


def test_invalid_ratio_and_negative_balance_are_422(client, token):
    headers = {"Authorization": f"Bearer {token}"}
    bad_ratio = client.post(
        "/api/dilution/calculate",
        json={"initial_taint_ratio": 1.5, "hops": []},
        headers=headers,
    )
    assert bad_ratio.status_code == 422
    bad_balance = client.post(
        "/api/dilution/calculate",
        json={"initial_taint_ratio": 0.5, "hops": [{"wallet_address": "A", "pre_balance": -5, "received_amount": 10}]},
        headers=headers,
    )
    assert bad_balance.status_code == 422
