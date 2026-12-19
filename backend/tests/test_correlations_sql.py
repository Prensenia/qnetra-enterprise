"""P08-F02: correlations uses one SQL query for shared node ids, with scope kept."""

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
def admin_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def test_correlations_finds_shared_nodes_in_sql(client, admin_token):
    from app.db import SessionLocal
    from app.models import CaseRow
    from app.store import CASES, save_case

    suffix = uuid.uuid4().hex[:10]
    case_a = f"TEST-CORR-A-{suffix}"
    case_b = f"TEST-CORR-B-{suffix}"
    hidden = f"TEST-CORR-H-{suffix}"
    shared = f"SHARED-NODE-{suffix}"
    base = {
        "nodes": [{"id": shared, "type": "CryptoWallet", "label": shared}],
        "edges": [],
        "owner_agency": "Cyber Cell Chandigarh",
    }
    save_case({"case_id": case_a, **base})
    save_case({"case_id": case_b, **base})
    save_case({"case_id": hidden, **base, "owner_agency": "FIU-IND Sandbox"})
    try:
        res = client.get(f"/api/v1/cases/{case_a}/correlations", headers={"Authorization": f"Bearer {admin_token}"})
        assert res.status_code == 200, res.text
        rows = {row["other_case"]: row["shared_nodes"] for row in res.json()["correlations"]}
        assert rows.get(case_b) == [shared]
        assert hidden not in rows
    finally:
        with SessionLocal() as db:
            db.query(CaseRow).filter(CaseRow.case_id.in_([case_a, case_b, hidden])).delete(synchronize_session=False)
            db.commit()
        for key in (case_a, case_b, hidden):
            CASES.pop(key, None)
