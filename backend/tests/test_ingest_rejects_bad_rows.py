"""Ingest rejects bad headers and bad rows with a locator instead of dropping them.

Covers FF-18: a file whose columns do not match the schema, a row with a blank
id, and a row whose amount is not a number each stop the import with a 400.
"""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


@pytest.fixture(autouse=True)
def _fresh_limits():
    from app import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()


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


def _filed_case(client) -> str:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Ingest Reject Fixture",
            "mobile": "9000000012",
            "email": "ingest.reject@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "ingest reject fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "reject@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    return created.json()["case_id"]


def _ingest(client, token, case_id, payload: bytes):
    return client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("statement.csv", io.BytesIO(payload), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(payload).hexdigest()},
    )


def test_missing_required_columns_is_rejected(client, token):
    case_id = _filed_case(client)
    payload = b"utr,amount\n420192830192,100\n"
    res = _ingest(client, token, case_id, payload)
    assert res.status_code == 400, res.text
    detail = res.json()["detail"]
    assert "source_id or source" in detail
    assert "target_id or target" in detail


def test_row_with_invalid_amount_is_rejected_with_locator(client, token):
    case_id = _filed_case(client)
    payload = b"source_id,target_id,amount\nACC_A,ACC_B,100\nACC_B,ACC_C,not-a-number\n"
    res = _ingest(client, token, case_id, payload)
    assert res.status_code == 400, res.text
    detail = res.json()["detail"]
    assert "line 3" in detail
    assert "amount" in detail


def test_ingest_rejects_a_type_outside_its_allowlist(client, token):
    case_id = _filed_case(client)
    content = b"%PDF-1.7\nnot a statement\n"
    res = client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("statement.csv", io.BytesIO(content), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(content).hexdigest()},
    )
    assert res.status_code == 400, res.text
    assert "detected pdf" in res.json()["detail"]

    headers = {"Authorization": f"Bearer {token}"}
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=headers).json()
    entries = trail["entries"] if isinstance(trail, dict) else trail
    assert any(e["action"] == "EVIDENCE_REJECTED" and "detected=pdf" in e["details"] for e in entries)


def test_sbi_bank_headers_are_mapped_not_dropped(client, token):
    case_id = _filed_case(client)
    payload = (
        b"Txn Date,UTR Number,Amount (INR),Debit Account No,Credit Account No\n"
        b"2026-12-10T10:00:00+05:30,420192830192,100,SBI_ACC_A,SBI_ACC_B\n"
    )
    res = client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("sbi_statement.csv", io.BytesIO(payload), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(payload).hexdigest(), "bank": "sbi"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["rows"] == 1
    graph = client.get(f"/api/v1/cases/{case_id}/graph", headers={"Authorization": f"Bearer {token}"}).json()
    edge = next(e for e in graph["edges"] if e["source"] == "SBI_ACC_A" and e["target"] == "SBI_ACC_B")
    assert edge["amount"] == 100
    assert edge["timestamp"] == "2026-12-10T10:00:00+05:30"
    assert edge["evidence_reference"] == "420192830192"
    assert edge["verification_status"] == "confirmed"


def test_unknown_bank_mapping_is_rejected(client, token):
    case_id = _filed_case(client)
    payload = b"source_id,target_id,amount\nACC_A,ACC_B,100\n"
    res = client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("statement.csv", io.BytesIO(payload), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(payload).hexdigest(), "bank": "unknown-bank"},
    )
    assert res.status_code == 400, res.text
    assert "Unknown bank mapping" in res.json()["detail"]


def test_row_with_blank_id_is_rejected_with_locator(client, token):
    case_id = _filed_case(client)
    payload = b"source_id,target_id,amount\nACC_A,ACC_B,100\n,ACC_C,50\n"
    res = _ingest(client, token, case_id, payload)
    assert res.status_code == 400, res.text
    detail = res.json()["detail"]
    assert "line 3" in detail
    assert "source_id is empty" in detail
