"""Evidence bytes kept in Postgres survive when the local disk blob is gone.

Needs the Postgres from docker-compose. If it is not reachable the module is
skipped with that reason instead of failing for the wrong cause.
"""

import hashlib
import io
from pathlib import Path

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

EVIDENCE = b"utr,amount\n111122223333,987654\n"


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:  # database down, migrations failed
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _fresh_limits():
    from app import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def officer_token(client):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@cybernautics.in", "password": "Admin@123"},
    )
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def _filed_case_with_evidence(client) -> tuple[str, str]:
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "DB Storage Test",
            "mobile": "9000000011",
            "email": "db.storage@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "db storage fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "dbtest@upi",
            "amount_inr": 1000,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    case_id = body["case_id"]
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={
            "client_sha256": hashlib.sha256(EVIDENCE).hexdigest(),
            "upload_token": body["upload_token"],
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    return case_id, uploaded.json()["server_sha256"]


def test_db_storage_keeps_download_and_export_after_disk_loss(client, officer_token, monkeypatch):
    from app.db import SessionLocal
    from app.models import EvidenceBlob, EvidenceFile

    monkeypatch.setenv("EVIDENCE_STORAGE", "db")
    case_id, digest = _filed_case_with_evidence(client)

    with SessionLocal() as db:
        row = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).first()
        assert row is not None
        evidence_id = row.id
        stored = str(row.storage_path or "")
        blob = db.get(EvidenceBlob, evidence_id)
        assert blob is not None, "upload with EVIDENCE_STORAGE=db must write a blob row"
        assert bytes(blob.content) == EVIDENCE
        assert blob.sha256 == digest
        assert blob.size_bytes == len(EVIDENCE)

    path = Path(stored)
    assert path.is_file()
    path.chmod(0o666)
    path.unlink()
    assert not path.exists()

    headers = {"Authorization": f"Bearer {officer_token}"}
    download = client.get(f"/api/v1/cases/{case_id}/evidence/{evidence_id}/download", headers=headers)
    assert download.status_code == 200, download.text
    assert download.content == EVIDENCE

    export = client.post("/api/report/sec63-pdf", json={"case_id": case_id}, headers=headers)
    assert export.status_code == 200, export.text
    assert digest.encode() in export.content
