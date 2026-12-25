"""Round-7 demo isolation: a demo session reads demo rows only and writes nothing.

The old production default kept demo sign-in on and no route read is_demo, so
the demo officer — same agency as the intake unit — could open every real case.
These are runtime checks against a live TestClient on a fresh database, not
source greps.
"""

import hashlib
import io
import json
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

CASE_BODY = {
    "complainant_name": "Demo Isolation",
    "mobile": "9000000033",
    "email": "real.victim@citizen.in",
    "city": "Chandigarh",
    "scam_type": "UPI fraud",
    "narrative": "round seven fixture",
    "incident_time": "2026-12-25T10:00:00+05:30",
    "victim_bank": "SBI",
    "victim_upi": "round.seven@upi",
    "amount_inr": 1000,
}
EVIDENCE = b"utr,amount\n420192830192,470000\n"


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
    # The demo and citizen routes are throttled per address; the suite's own
    # traffic must not decide whether these tests run.
    ratelimit.reset()
    yield
    ratelimit.reset()


def _clear_demo_switch() -> None:
    """Remove the runtime demo toggle so the no-row default is testable.

    The row is an operator switch, not evidence or audit data; an earlier test
    module may have written one. Deleting it restores the fresh-database state.
    """
    from sqlalchemy import delete

    from app.db import DEMO_LOGIN_SETTING_KEY, SessionLocal
    from app.models import RuntimeSettingRow

    with SessionLocal() as session:
        session.execute(delete(RuntimeSettingRow).where(RuntimeSettingRow.key == DEMO_LOGIN_SETTING_KEY))
        session.commit()


def _file_real_case(client) -> str:
    """File one anonymous complaint: a real, non-demo case owned by the intake unit."""
    res = client.post("/api/v1/citizen/cases", json={**CASE_BODY, "email": f"real.{uuid.uuid4().hex[:8]}@citizen.in"})
    assert res.status_code == 200, res.text
    return res.json()["case_id"]


def _insert_demo_case(case_id: str) -> None:
    """Seed one is_demo case row directly, the way migration 0018 marked live demo rows.

    The owner agency matches the demo officer's, so only the is_demo rule — not
    the unit check — can keep this case out of a real session.
    """
    data = {
        "case_id": case_id,
        "title": "Demo isolation fixture",
        "complainant": {"name": "Demo Victim", "email": "victim.demo@citizen.in"},
        "nodes": [],
        "edges": [],
        "total_inr": 100,
        "owner_agency": "Cyber Cell Chandigarh",
        "created_at": "2026-12-25T00:00:00Z",
    }
    from app.db import SessionLocal
    from app.models import CaseRow

    with SessionLocal() as session:
        session.add(CaseRow(case_id=case_id, data=json.dumps(data), is_demo=True))
        session.commit()


def _demo_officer_token() -> str:
    """A demo officer session minted directly, so the app layer is tested even
    while demo sign-in is off (a leaked or stale token must change nothing)."""
    from app.auth import create_token
    from app.db import SessionLocal
    from app.models import UserRow
    from app.security import hash_password

    email = "demo.officer@demo.qnetra.in"
    with SessionLocal() as session:
        if session.get(UserRow, email) is None:
            session.add(
                UserRow(
                    email=email,
                    password=hash_password(uuid.uuid4().hex),
                    role="Demo Officer",
                    name="Demo Officer",
                    badge="DEMO",
                    agency="Cyber Cell Chandigarh",
                    email_verified=True,
                    is_demo=True,
                )
            )
            session.commit()
    return create_token(email, "Demo Officer")


def _admin_headers(client) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_production_with_no_switch_row_refuses_demo_sign_in(client, monkeypatch):
    from app import db

    _clear_demo_switch()
    monkeypatch.setattr(db, "APP_ENV", "production")
    monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)
    assert db.demo_login_enabled() is False
    res = client.post("/api/v1/auth/demo-login", json={"email": "demo.officer@demo.qnetra.in"})
    assert res.status_code == 403, res.text


def test_demo_session_cannot_read_or_write_a_real_case(client, monkeypatch):
    """Demo mode off: even a minted demo token gets 403 on read and on write."""
    from app import db

    _clear_demo_switch()
    monkeypatch.setattr(db, "APP_ENV", "production")
    monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)
    case_id = _file_real_case(client)
    headers = {"Authorization": f"Bearer {_demo_officer_token()}"}

    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers)
    assert detail.status_code == 403, detail.text
    graph = client.get(f"/api/v1/cases/{case_id}/graph", headers=headers)
    assert graph.status_code == 403, graph.text
    queue = client.get("/api/v1/citizen/cases", headers=headers)
    assert queue.status_code == 200, queue.text
    assert case_id not in {row["case_id"] for row in queue.json()}

    # Writes are refused before any parsing or storage, by the shared guards.
    notice = client.post(f"/api/v1/cases/{case_id}/generate-notice", headers=headers, json={"target": "VASP"})
    assert notice.status_code == 403, notice.text
    ingest = client.post(
        "/api/v1/ingest/batch",
        headers=headers,
        files={"file": ("x.csv", io.BytesIO(b"source_id,target_id,amount,asset\nA,B,10,INR\n"), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(b"source_id,target_id,amount,asset\nA,B,10,INR\n").hexdigest()},
    )
    assert ingest.status_code == 403, ingest.text
    export = client.post("/api/report/sec63-pdf", json={"case_id": case_id}, headers=headers)
    assert export.status_code == 403, export.text
    complaint = client.post(
        "/api/v1/citizen/cases",
        json={**CASE_BODY, "email": f"filed.by.demo.{uuid.uuid4().hex[:8]}@citizen.in"},
        headers=headers,
    )
    assert complaint.status_code == 403, complaint.text


def test_demo_mode_on_reads_demo_rows_but_never_writes(client, monkeypatch):
    """The operator's showcase switch: demo rows readable, writes still 403."""
    from app import db
    from app.db import set_demo_login_enabled

    _clear_demo_switch()
    monkeypatch.setattr(db, "APP_ENV", "production")
    monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)
    assert set_demo_login_enabled(True, "round7-test") is True

    res = client.post("/api/v1/auth/demo-login", json={"email": "demo.officer@demo.qnetra.in"})
    assert res.status_code == 200, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}

    demo_case = f"DEMO-{uuid.uuid4().hex[:10]}"
    _insert_demo_case(demo_case)
    real_case = _file_real_case(client)

    readable = client.get(f"/api/v1/citizen/cases/{demo_case}", headers=headers)
    assert readable.status_code == 200, readable.text
    assert readable.json()["case_id"] == demo_case
    blocked = client.get(f"/api/v1/citizen/cases/{real_case}", headers=headers)
    assert blocked.status_code == 403, blocked.text
    queue = client.get("/api/v1/citizen/cases", headers=headers)
    ids = {row["case_id"] for row in queue.json()}
    assert demo_case in ids
    assert real_case not in ids

    notice = client.post(f"/api/v1/cases/{demo_case}/generate-notice", headers=headers, json={"target": "VASP"})
    assert notice.status_code == 403, notice.text
    upload = client.post(
        f"/api/v1/citizen/cases/{demo_case}/evidence",
        headers=headers,
        files={"file": ("x.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={"client_sha256": hashlib.sha256(EVIDENCE).hexdigest()},
    )
    assert upload.status_code == 403, upload.text
    dilution = client.post(
        "/api/dilution/calculate",
        headers=headers,
        json={
            "case_id": demo_case,
            "initial_taint_ratio": 1.0,
            "hops": [{"wallet_address": "TXYZ", "pre_balance": 0, "received_amount": 100}],
        },
    )
    assert dilution.status_code == 403, dilution.text


def test_real_session_never_sees_demo_rows(client):
    admin_headers = _admin_headers(client)
    demo_case = f"DEMO-{uuid.uuid4().hex[:10]}"
    _insert_demo_case(demo_case)
    real_case = _file_real_case(client)

    detail = client.get(f"/api/v1/citizen/cases/{demo_case}", headers=admin_headers)
    assert detail.status_code == 403, detail.text
    queue = client.get("/api/v1/citizen/cases", headers=admin_headers)
    ids = {row["case_id"] for row in queue.json()}
    assert demo_case not in ids
    assert real_case in ids
    ok = client.get(f"/api/v1/citizen/cases/{real_case}", headers=admin_headers)
    assert ok.status_code == 200, ok.text


def test_dashboard_summary_and_access_report_are_demo_scoped(client):
    """Round-7 audit follow-up: the dashboard used unfiltered list_cases.

    A demo session must not see real case ids, titles or officer emails, and a
    real officer's totals must not count demo rows.
    """
    demo_case = f"DEMO-{uuid.uuid4().hex[:10]}"
    _insert_demo_case(demo_case)
    real_case = _file_real_case(client)

    demo_login = client.post("/api/v1/auth/demo-login", json={"email": "demo.officer@demo.qnetra.in"})
    assert demo_login.status_code == 200, demo_login.text
    demo_headers = {"Authorization": f"Bearer {demo_login.json()['access_token']}"}

    demo_summary = client.get("/api/v1/dashboard/summary?limit=500", headers=demo_headers)
    assert demo_summary.status_code == 200, demo_summary.text
    demo_ids = {row["case_id"] for row in demo_summary.json()["bridge_queue"]}
    assert demo_case in demo_ids
    assert real_case not in demo_ids
    demo_report = client.get("/api/v1/dashboard/access-report", headers=demo_headers)
    assert demo_report.status_code == 200, demo_report.text
    report_cases = {row["case_id"] for row in demo_report.json()["entries"]}
    assert real_case not in report_cases
    assert "*" not in report_cases

    admin_headers = _admin_headers(client)
    # The queue is paged; ask for the whole page so the row must be there.
    real_summary = client.get("/api/v1/dashboard/summary?limit=500", headers=admin_headers)
    assert real_summary.status_code == 200, real_summary.text
    real_ids = {row["case_id"] for row in real_summary.json()["bridge_queue"]}
    assert real_case in real_ids
    assert demo_case not in real_ids
    real_report = client.get("/api/v1/dashboard/access-report", headers=admin_headers)
    assert real_report.status_code == 200, real_report.text
    real_report_cases = {row["case_id"] for row in real_report.json()["entries"]}
    assert demo_case not in real_report_cases


def test_env_override_forces_demo_sign_in_on_in_production(client, monkeypatch):
    """The explicit env override stays: Pranshu can switch the live demo on."""
    from app import db

    _clear_demo_switch()
    monkeypatch.setattr(db, "APP_ENV", "production")
    monkeypatch.setenv("DEMO_LOGIN_ENABLED", "1")
    try:
        assert db.demo_login_enabled() is True
        res = client.post("/api/v1/auth/demo-login", json={"email": "demo.auditor@demo.qnetra.in"})
        assert res.status_code == 200, res.text
    finally:
        monkeypatch.delenv("DEMO_LOGIN_ENABLED", raising=False)


def test_the_guard_marks_exactly_the_mock_accounts():
    """The guard's address set and the login route's account map cannot drift."""
    from app.auth import DEMO_EMAILS
    from app.routers.auth import DEMO_ACCOUNTS

    assert set(DEMO_ACCOUNTS) == set(DEMO_EMAILS)


def test_a_real_address_containing_demo_is_not_treated_as_demo(client):
    """Round-7 audit follow-up: the ".demo." substring caught real registrations.

    Someone whose address merely contains "demo" registers, files and reads
    their own complaint like any other citizen.
    """
    from app import ratelimit

    ratelimit.reset()
    email = f"rahul.demo.sharma.{uuid.uuid4().hex[:8]}@example.in"
    registered = client.post(
        "/api/v1/auth/register",
        json={"name": "Rahul Sharma", "email": email, "password": "Rahul@123", "role": "Citizen"},
    )
    assert registered.status_code == 200, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    created = client.post(
        "/api/v1/citizen/cases",
        headers=headers,
        json={**CASE_BODY, "complainant_name": "Rahul Sharma", "email": email},
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]
    detail = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    queue = client.get("/api/v1/citizen/cases", headers=headers)
    assert case_id in {row["case_id"] for row in queue.json()}
