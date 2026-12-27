"""Problem-hunter round 4: webhook amount validation."""

import uuid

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
def admin_headers(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed account unavailable: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_webhook_refuses_negative_and_non_finite_amounts(client, admin_headers):
    from app.db import SessionLocal, get_case
    from app.models import CaseRow
    from app.store import CASES, save_case

    case_id = f"TEST-WEBHOOK-{uuid.uuid4().hex[:8]}"
    save_case(
        {
            "case_id": case_id,
            "title": "Webhook Fixture",
            "totals": {"INR": {"amount": 100, "decimals": 2}, "USDT": {"amount": 0, "decimals": 6}},
            "nodes": [],
            "edges": [],
        }
    )
    try:
        for amount in (-50, "NaN", "Infinity", "not-a-number"):
            res = client.post(
                "/api/v1/ingest/webhook",
                headers=admin_headers,
                json={"case_id": case_id, "source_id": "WH_SRC", "target_id": "WH_TGT", "amount": amount, "asset": "INR"},
            )
            assert res.status_code == 400, (amount, res.status_code, res.text)
            assert "amount" in res.json()["detail"].lower()
        case = get_case(case_id) or {}
        assert case.get("totals", {}).get("INR", {}).get("amount") == 100
        assert case.get("edges") == []
        assert case.get("nodes") == []
    finally:
        with SessionLocal() as session:
            session.query(CaseRow).filter(CaseRow.case_id == case_id).delete(synchronize_session=False)
            session.commit()
        CASES.pop(case_id, None)
