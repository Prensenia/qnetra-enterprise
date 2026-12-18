"""Ingest keeps the file it read, and every claim cites it.

Needs the Postgres from docker-compose. If it is not reachable the module is
skipped with that reason instead of failing for the wrong cause.
"""

import hashlib
import io
from pathlib import Path

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

# Two hops: the first row carries a UTR, the second does not.
CSV = (
    "source_id,target_id,source_type,target_type,amount,asset,timestamp,utr\n"
    "ACC_A,ACC_B,BankAccount,UPI,1000,INR,2026-12-10T10:00:00+05:30,432918475612\n"
    "ACC_B,ACC_C,UPI,BankAccount,500,INR,2026-12-10T11:00:00+05:30,\n"
).encode()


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
def officer_token(client):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@cybernautics.in", "password": "Admin@123"},
    )
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def _filed_case(client, name: str = "Ingest Provenance") -> str:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": name,
            "mobile": "9000000002",
            "email": "ingest.provenance@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "provenance fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "provenance@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    return created.json()["case_id"]


def _ingest(client, token, case_id, payload: bytes = CSV, with_digest: bool = True, filename: str = "statement.csv"):
    data = {"case_id": case_id}
    if with_digest:
        data["client_sha256"] = hashlib.sha256(payload).hexdigest()
    return client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename, io.BytesIO(payload), "text/csv")},
        data=data,
    )


def _evidence_ids(case_id: str) -> list[str]:
    from app.db import SessionLocal
    from app.models import EvidenceFile

    with SessionLocal() as db:
        return [str(r.id) for r in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()]


def test_ingest_stores_the_bytes_and_cites_them_on_every_row(client, officer_token):
    case_id = _filed_case(client)
    res = _ingest(client, officer_token, case_id)
    assert res.status_code == 200, res.text
    assert res.json()["rows"] == 2

    from app.db import SessionLocal
    from app.models import EvidenceFile

    with SessionLocal() as db:
        rows = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
        assert len(rows) == 1
        row = rows[0]
        assert row.client_sha256 == hashlib.sha256(CSV).hexdigest()
        assert row.server_sha256 == row.client_sha256
        stored = Path(str(row.storage_path))
        assert stored.is_file()
        assert stored.read_bytes() == CSV
        # Local WORM stand-in: the stored blob must be read-only after capture.
        assert (stored.stat().st_mode & 0o222) == 0

    graph = client.get(
        f"/api/v1/cases/{case_id}/graph",
        headers={"Authorization": f"Bearer {officer_token}"},
    ).json()
    # Only the rows this file created: the case itself already has nodes from
    # the complaint form, which this wave does not change.
    imported_nodes = [n for n in graph["nodes"] if n["id"].startswith("ACC_")]
    assert len(imported_nodes) == 3
    assert graph["edges"]
    stored_ids = _evidence_ids(case_id)
    for item in imported_nodes + graph["edges"]:
        assert item["evidence_id"] in stored_ids, item
        assert item["source_locator"], item
        assert item["confidence"] in (0.5, 1.0), item
        assert item["verification_status"] in {"alleged", "confirmed"}, item


def test_only_a_row_with_a_utr_is_confirmed(client, officer_token):
    case_id = _filed_case(client)
    assert _ingest(client, officer_token, case_id).status_code == 200
    graph = client.get(
        f"/api/v1/cases/{case_id}/graph",
        headers={"Authorization": f"Bearer {officer_token}"},
    ).json()

    confirmed = [e for e in graph["edges"] if e["verification_status"] == "confirmed"]
    alleged = [e for e in graph["edges"] if e["verification_status"] == "alleged"]
    assert len(confirmed) == 1
    assert len(alleged) == 1
    # The reference is stored with the confirmation, so a reader can check it.
    assert confirmed[0]["evidence_reference"] == "432918475612"
    assert confirmed[0]["confidence"] == 1.0
    assert alleged[0]["evidence_reference"] is None
    assert alleged[0]["confidence"] == 0.5
    # A confirmed node must carry the same reference rule as an edge.
    for node in [n for n in graph["nodes"] if n["id"].startswith("ACC_")]:
        if node["verification_status"] == "confirmed":
            assert node["evidence_reference"]


def test_ingest_without_the_client_digest_is_rejected(client, officer_token):
    case_id = _filed_case(client)
    res = _ingest(client, officer_token, case_id, with_digest=False)
    assert res.status_code == 400
    assert "client_sha256" in res.json()["detail"]
    assert _evidence_ids(case_id) == []


def test_evidence_download_returns_the_stored_bytes(client, officer_token):
    case_id = _filed_case(client)
    assert _ingest(client, officer_token, case_id).status_code == 200
    evidence_id = _evidence_ids(case_id)[0]

    res = client.get(
        f"/api/v1/cases/{case_id}/evidence/{evidence_id}/download",
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert res.status_code == 200, res.text
    assert res.content == CSV
    assert "attachment" in res.headers["content-disposition"]

    trail = client.get(
        f"/api/v1/cases/{case_id}/audit-trail",
        headers={"Authorization": f"Bearer {officer_token}"},
    ).json()
    downloads = [e for e in trail["entries"] if e.get("action") == "EVIDENCE_DOWNLOAD"]
    assert downloads, "a download must leave an audit row"
    assert "matched=yes" in downloads[-1]["details"]


def test_evidence_download_refuses_altered_bytes(client, officer_token):
    case_id = _filed_case(client)
    assert _ingest(client, officer_token, case_id).status_code == 200
    evidence_id = _evidence_ids(case_id)[0]

    from app.db import SessionLocal
    from app.models import EvidenceFile

    with SessionLocal() as db:
        row = db.get(EvidenceFile, evidence_id)
        assert row is not None
        path = Path(str(row.storage_path))
    original = path.read_bytes()
    try:
        path.chmod(0o666)
        path.write_bytes(b"altered after capture")
        res = client.get(
            f"/api/v1/cases/{case_id}/evidence/{evidence_id}/download",
            headers={"Authorization": f"Bearer {officer_token}"},
        )
        assert res.status_code == 409, res.text
        assert "does not match" in res.json()["detail"]
    finally:
        path.write_bytes(original)
        path.chmod(0o444)

    trail = client.get(
        f"/api/v1/cases/{case_id}/audit-trail",
        headers={"Authorization": f"Bearer {officer_token}"},
    ).json()
    downloads = [e for e in trail["entries"] if e.get("action") == "EVIDENCE_DOWNLOAD"]
    assert downloads, "a refused download must leave an audit row too"
    assert "matched=no" in downloads[-1]["details"]
