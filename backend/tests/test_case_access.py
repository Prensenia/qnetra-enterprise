"""One case-scope rule for every route that names a case (F-03, D9).

F-03 was reproduced live: a citizen token read another citizen's audit chain,
with officer email, role and client IP in the body. These tests pin the 403 for
a citizen, the 403 for another unit, and the 200 for the owning unit.
"""

import hashlib
import inspect
import io
import uuid
from collections.abc import Callable, Iterable, Iterator
from typing import Any, cast

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402

CSV = b"source_id,target_id,amount,asset,timestamp,utr\nACC_X,ACC_Y,100,INR,2026-12-10T10:00:00+05:30,432918475612\n"
OWNING_AGENCY = "Cyber Cell Chandigarh"
OTHER_EMAIL = f"other.unit.{uuid.uuid4().hex[:8]}@example.invalid"

# Routes that name a case in the path, and the three that name it in the body.
PATH_ROUTES = {
    ("GET", "/api/v1/cases/{case_id}/graph"),
    ("GET", "/api/v1/cases/{case_id}/graph/analytics"),
    ("GET", "/api/v1/cases/{case_id}/audit"),
    ("GET", "/api/v1/cases/{case_id}/audit-trail"),
    ("GET", "/api/v1/cases/{case_id}/evidence/{evidence_id}/download"),
    ("GET", "/api/v1/cases/{case_id}/correlations"),
    ("GET", "/api/v1/cases/{case_id}/persons"),
    ("POST", "/api/v1/cases/{case_id}/persons"),
    ("PATCH", "/api/v1/cases/{case_id}/persons/{person_id}"),
    ("DELETE", "/api/v1/cases/{case_id}/persons/{person_id}"),
    ("GET", "/api/v1/cases/{case_id}/cashout-hops"),
    ("POST", "/api/v1/cases/{case_id}/cashout-hops"),
    ("PATCH", "/api/v1/cases/{case_id}/cashout-hops/{hop_id}"),
    ("DELETE", "/api/v1/cases/{case_id}/cashout-hops/{hop_id}"),
    ("POST", "/api/v1/cases/{case_id}/generate-notice"),
    ("POST", "/api/v1/cases/{case_id}/known-good"),
    ("GET", "/api/v1/citizen/cases/{case_id}"),
    ("POST", "/api/v1/citizen/cases/{case_id}/evidence"),
}
BODY_ROUTES = {
    ("POST", "/api/v1/analyze/{case_id}"),
    ("POST", "/api/v1/officer/ai-agent/{case_id}"),
    ("POST", "/api/v1/ingest/batch"),
    ("POST", "/api/v1/ingest/webhook"),
    ("POST", "/api/report/sec63-pdf"),
}
# P19-F01: wallet routes resolve the stored case and call assert_case_access too.
WALLET_ROUTES = {
    ("GET", "/api/hops/{wallet_id}"),
    ("GET", "/api/risk/{wallet_id}"),
}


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
    # This module files its own complaint; the shared per-IP window must not
    # decide whether the scope tests run.
    ratelimit.reset()
    yield
    ratelimit.reset()


def _login(client, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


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


@pytest.fixture(scope="module")
def other_token(client):
    from app.db import SessionLocal
    from app.models import UserRow
    from app.security import hash_password

    with SessionLocal() as session:
        if session.get(UserRow, OTHER_EMAIL) is None:
            session.add(
                UserRow(
                    email=OTHER_EMAIL,
                    password=hash_password("Other@123"),
                    role="Lead Investigator",
                    name="Other Unit Officer",
                    badge="BADGE-909",
                    agency="FIU-IND Sandbox",
                )
            )
            session.commit()
    return _login(client, OTHER_EMAIL, "Other@123")


@pytest.fixture(scope="module")
def owned_case(client, admin_token) -> str:
    """A case that the seeded officer's unit has worked, so it has an owner."""
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Scope Fixture",
            "mobile": "9000000003",
            "email": "scope.fixture@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "scope fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "scope@upi",
            "amount_inr": 100,
        },
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["case_id"]
    ingested = client.post(
        "/api/v1/ingest/batch",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("scope.csv", io.BytesIO(CSV), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(CSV).hexdigest()},
    )
    assert ingested.status_code == 200, ingested.text
    return case_id


def test_a_citizen_cannot_read_the_audit_chain(client, citizen_token, owned_case):
    headers = {"Authorization": f"Bearer {citizen_token}"}
    for suffix in ("audit", "audit-trail"):
        res = client.get(f"/api/v1/cases/{owned_case}/{suffix}", headers=headers)
        assert res.status_code == 403, (suffix, res.status_code, res.text)
        assert "staff" in res.json()["detail"].lower()


def test_an_officer_from_another_unit_cannot_read_the_audit_chain(client, other_token, owned_case):
    headers = {"Authorization": f"Bearer {other_token}"}
    for suffix in ("audit", "audit-trail"):
        res = client.get(f"/api/v1/cases/{owned_case}/{suffix}", headers=headers)
        assert res.status_code == 403, (suffix, res.status_code, res.text)
        assert "another unit" in res.json()["detail"].lower()


def test_the_owning_unit_reads_the_audit_chain(client, admin_token, owned_case):
    headers = {"Authorization": f"Bearer {admin_token}"}
    audit = client.get(f"/api/v1/cases/{owned_case}/audit", headers=headers)
    assert audit.status_code == 200, audit.text
    trail = client.get(f"/api/v1/cases/{owned_case}/audit-trail", headers=headers)
    assert trail.status_code == 200, trail.text
    assert trail.json()["case_id"] == owned_case


def _all_routes(app: Any) -> Iterator[Any]:
    """Every effective route, also inside the lazy included routers of FastAPI 0.168+."""
    for route in app.routes:
        contexts = getattr(route, "effective_route_contexts", None)
        if callable(contexts):
            emit = cast(Callable[[], Iterable[Any]], contexts)
            yield from emit()
        else:
            yield route


def test_every_case_route_names_the_scope_guard(client):
    from app.main import app

    guarded = PATH_ROUTES | BODY_ROUTES | WALLET_ROUTES
    for method, path in guarded:
        route = next(
            (r for r in _all_routes(app) if getattr(r, "path", None) == path and method in getattr(r, "methods", set())),
            None,
        )
        assert route is not None, f"{method} {path} is missing"
        endpoint = getattr(route, "endpoint", None)
        assert endpoint is not None, f"{method} {path} has no endpoint"
        source = inspect.getsource(endpoint)
        assert "assert_case_access" in source, f"{method} {path} has no case-scope guard"


def test_no_case_route_is_missing_from_the_guard_table(client):
    from app.main import app

    guarded = PATH_ROUTES | BODY_ROUTES
    for route in _all_routes(app):
        path = getattr(route, "path", "")
        if "{case_id}" not in path:
            continue
        for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
            assert (method, path) in guarded, f"{method} {path} is not in the guard table"


def _file_complaint(client, email: str, name: str = "Scope Complaint", token: str = "") -> str:
    created = client.post(
        "/api/v1/citizen/cases",
        headers={"Authorization": f"Bearer {token}"} if token else {},
        json={
            "complainant_name": name,
            "mobile": "9000000009",
            "email": email,
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "the victim was told to pay a fake customs fee",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "victim@upi",
            "amount_inr": 2500,
        },
    )
    assert created.status_code == 200, created.text
    return created.json()["case_id"]


def test_cross_unit_staff_blocked_from_unclaimed_complaint(client, admin_token, other_token):
    """A newly filed complaint belongs to one desk, from the moment it is filed.

    Before this, owner_agency was empty until someone wrote to the case, and the
    scope check only ran when it was set, so any staff account read any new
    complaint with the victim's name, mobile, email and narrative.
    """
    case_id = _file_complaint(client, "cross.unit@example.in")
    foreign = client.get(f"/api/v1/citizen/cases/{case_id}", headers={"Authorization": f"Bearer {other_token}"})
    assert foreign.status_code == 403, foreign.text
    assert "another unit" in foreign.json()["detail"].lower()
    own = client.get(f"/api/v1/citizen/cases/{case_id}", headers={"Authorization": f"Bearer {admin_token}"})
    assert own.status_code == 200, own.text
    assert own.json()["owner_agency"] == OWNING_AGENCY
    assert own.json()["complainant"]["mobile"] == "9000000009"


def test_unverified_email_registration_cannot_read_complaint(client):
    """Sharing a complainant's address is not proof of owning it.

    Before this, anyone could register the complainant's mailbox and read the
    complaint that names it.
    """
    email = f"takeover.{uuid.uuid4().hex[:8]}@example.in"
    case_id = _file_complaint(client, email, name="Takeover Target")
    registered = client.post(
        "/api/v1/auth/register",
        json={"name": "Attacker", "email": email, "password": "Attacker@123", "role": "Citizen"},
    )
    assert registered.status_code == 200, registered.text
    token = registered.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    res = client.get(f"/api/v1/citizen/cases/{case_id}", headers=headers)
    assert res.status_code in (403, 404), res.text
    listed = client.get("/api/v1/citizen/cases", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json() == []


def test_the_citizen_queue_is_ordered_newest_first_and_paged(client, admin_token):
    first = _file_complaint(client, "queue.one@example.in", name="Queue One")
    second = _file_complaint(client, "queue.two@example.in", name="Queue Two")
    headers = {"Authorization": f"Bearer {admin_token}"}
    page = client.get("/api/v1/citizen/cases?limit=1&offset=0", headers=headers)
    assert page.status_code == 200, page.text
    body = page.json()
    assert len(body) == 1
    assert body[0]["case_id"] == second, (first, second, body[0]["case_id"])
    next_page = client.get("/api/v1/citizen/cases?limit=1&offset=1", headers=headers)
    assert next_page.status_code == 200, next_page.text
    assert [row["case_id"] for row in next_page.json()] == [first]


def test_a_citizen_queue_page_only_lists_own_complaints(client):
    """The queue lists a citizen's own complaints and nobody else's.

    Round 7 moved this off the seeded demo account: a demo session now lists
    is_demo rows only, so the email-scope rule needs a real registered citizen
    to prove itself.
    """
    email = f"own.queue.{uuid.uuid4().hex[:8]}@example.in"
    registered = client.post(
        "/api/v1/auth/register",
        json={"name": "Queue Citizen", "email": email, "password": "Queue@123", "role": "Citizen"},
    )
    assert registered.status_code == 200, registered.text
    token = registered.json()["access_token"]
    # Filed while signed in, so the unverified account's queue records the creator.
    own = _file_complaint(client, email, name="Own Queue Case", token=token)
    foreign = _file_complaint(client, "not.own.queue@example.in", name="Foreign Queue Case")
    headers = {"Authorization": f"Bearer {token}"}
    res = client.get("/api/v1/citizen/cases?limit=500", headers=headers)
    assert res.status_code == 200, res.text
    ids = {row["case_id"] for row in res.json()}
    assert own in ids
    assert foreign not in ids


def test_the_legacy_export_route_is_gone(client):
    from app.main import app

    paths = {getattr(route, "path", "") for route in _all_routes(app)}
    assert not any(path.endswith("/export-pdf") for path in paths)
