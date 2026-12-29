"""Wave 3 integration proof against a real Postgres.

Bytes go in and come back equal, the audit links hold after a case event, a
citizen cannot read the officer trail, /health checks every dependency, and a
backup restores into a scratch database.
"""

import hashlib
import io
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]


def _bash() -> str | None:
    """The bash that runs these scripts on this host.

    On Windows, `bash` may resolve to WSL, which cannot see a D: path. Git Bash
    is the shell the scripts are written for, so prefer it when present.
    """
    override = os.environ.get("BASH_BIN")
    if override:
        return override
    for candidate in (r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files\Git\usr\bin\bash.exe"):
        if Path(candidate).exists():
            return candidate
    return shutil.which("bash")


CSV = b"source_id,target_id,amount,asset,timestamp,utr\nACC_A,ACC_B,250,INR,2026-12-10T10:00:00+05:30,432918475699\n"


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
def _fresh_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()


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


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _case_with_evidence(client) -> tuple[str, str]:
    """File a complaint, upload one CSV, and return (case_id, evidence_id)."""
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Wave Three Fixture",
            "mobile": "9000000011",
            "email": "wave3.fixture@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "wave 3 fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "wave3@upi",
            "amount_inr": 250,
        },
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]
    token = created.json()["upload_token"]
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("wave3.csv", io.BytesIO(CSV), "text/csv")},
        data={"client_sha256": hashlib.sha256(CSV).hexdigest(), "upload_token": token},
    )
    assert uploaded.status_code == 200, uploaded.text
    evidence_id = ""
    trail = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=_auth(_TOKEN["admin"]))
    if trail.status_code == 200:
        rows = trail.json().get("evidence") or []
        evidence_id = rows[0]["id"] if rows else ""
    return case_id, evidence_id


# Filled by the tests below so the helper can read the trail without another
# fixture plumbing pass; the admin login is deterministic in this test setup.
_TOKEN: dict[str, str] = {}


def test_health_public_is_short_and_details_need_staff(client, admin_token):
    """P04-F02: the public probe shows status only; revisions and provider are staff-only."""
    res = client.get("/health")
    assert res.status_code == 200, res.text
    public = res.json()
    assert public["status"] == "ok"
    assert "env" not in public
    assert "checks" not in public
    assert "expected" not in res.text and "provider" not in res.text
    assert client.get("/health/details").status_code == 401
    details = client.get("/health/details", headers=_auth(admin_token))
    assert details.status_code == 200, details.text
    body = details.json()
    assert body["status"] == "ok"
    assert body["env"]
    for name in ("database", "evidence", "migrations", "llm"):
        assert body["checks"][name]["status"] == "ok", (name, body["checks"][name])
    assert body["checks"]["llm"]["enabled"] is False


def test_evidence_bytes_come_back_equal(client, admin_token):
    _TOKEN["admin"] = admin_token
    case_id, evidence_id = _case_with_evidence(client)
    assert evidence_id, "the evidence row was not written"
    res = client.get(f"/api/v1/cases/{case_id}/evidence/{evidence_id}/download", headers=_auth(admin_token))
    assert res.status_code == 200, res.text
    assert res.content == CSV
    assert hashlib.sha256(res.content).hexdigest() == hashlib.sha256(CSV).hexdigest()


def test_audit_links_hold_after_a_case_event(client, admin_token):
    _TOKEN["admin"] = admin_token
    case_id, _ = _case_with_evidence(client)
    res = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=_auth(admin_token))
    assert res.status_code == 200, res.text
    entries = res.json()["entries"]
    assert len(entries) >= 2
    for entry in entries:
        if entry.get("expected_prev_hash"):
            assert entry["prev_hash"] == entry["expected_prev_hash"]


def test_a_citizen_cannot_read_the_audit_trail(client, citizen_token, admin_token):
    _TOKEN["admin"] = admin_token
    case_id, _ = _case_with_evidence(client)
    res = client.get(f"/api/v1/cases/{case_id}/audit-trail", headers=_auth(citizen_token))
    assert res.status_code == 403, res.text


def _postgres_container() -> str | None:
    """Running Docker container that serves Postgres, or None.

    POSTGRES_CONTAINER picks one explicitly (the same variable the backup and
    restore scripts read). Otherwise the Compose default name is used when it is
    running, and any running container whose name mentions postgres.
    """
    if shutil.which("docker") is None:
        return None
    probe = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True)
    if probe.returncode != 0:
        return None
    names = [line.strip() for line in probe.stdout.splitlines() if line.strip()]
    override = os.environ.get("POSTGRES_CONTAINER", "").strip()
    if override:
        return override if override in names else None
    if "q-netra-postgres-1" in names:
        return "q-netra-postgres-1"
    for name in names:
        if "postgres" in name.lower():
            return name
    return None


def _docker_ready() -> bool:
    return _postgres_container() is not None


@pytest.mark.skipif(not _docker_ready(), reason="Docker Postgres is not running")
def test_backup_then_restore_into_a_scratch_database(tmp_path, client):
    from sqlalchemy import create_engine, text

    from app.config import DATABASE_URL, POSTGRES_DB, POSTGRES_USER

    container = _postgres_container()
    assert container, "Docker Postgres container not found"
    bash = _bash()
    if not bash:
        pytest.skip("no bash available for the backup scripts")
    backup_root = tmp_path / "backups"
    env = {**os.environ, "BACKUP_ROOT": str(backup_root), "POSTGRES_CONTAINER": container}
    backup = subprocess.run([bash, str(REPO_ROOT / "scripts" / "backup.sh")], env=env, capture_output=True, text=True)
    assert backup.returncode == 0, backup.stdout + backup.stderr
    dumps = list(backup_root.glob("*/postgres.dump"))
    assert dumps, "no dump was written"

    # Refusing without --yes is part of the contract, so prove it first.
    refused = subprocess.run(
        [bash, str(REPO_ROOT / "scripts" / "restore.sh"), str(dumps[0].parent)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert refused.returncode == 2
    assert "--yes" in refused.stderr

    scratch = f"{POSTGRES_DB}_restore_{uuid.uuid4().hex[:6]}"
    created = subprocess.run(
        ["docker", "exec", container, "createdb", "-U", POSTGRES_USER, scratch],
        capture_output=True,
        text=True,
    )
    assert created.returncode == 0, created.stderr
    try:
        restore = subprocess.run(
            [bash, str(REPO_ROOT / "scripts" / "restore.sh"), "--yes", "--database", scratch, str(dumps[0].parent)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert restore.returncode == 0, restore.stdout + restore.stderr

        scratch_url = DATABASE_URL.rsplit("/", 1)[0] + "/" + scratch
        scratch_engine = create_engine(scratch_url)
        try:
            with scratch_engine.connect() as conn:
                restored = conn.execute(text("SELECT count(*) FROM cases")).scalar()
        finally:
            scratch_engine.dispose()
        with create_engine(DATABASE_URL).connect() as conn:
            source = conn.execute(text("SELECT count(*) FROM cases")).scalar()
        assert restored == source
    finally:
        subprocess.run(
            ["docker", "exec", container, "dropdb", "-U", POSTGRES_USER, "--if-exists", scratch],
            capture_output=True,
            text=True,
        )
