"""Two evidence uploads with one token: exactly one wins.

The two requests run in real threads, each on its own event loop, so the case
lock in the upload route is exercised the way two browsers would exercise it.
The token check is slowed down on purpose to widen the window between reading
the stored digest and burning it: with the lock the second request waits and
then sees the token spent; without it both read the same unspent digest.
"""

import asyncio
import hashlib
import threading
import time

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

import httpx  # noqa: E402

from app import ratelimit  # noqa: E402

PAYLOAD = b"utr,amount\n420192830193,500\n"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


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
    ratelimit.reset()
    yield
    ratelimit.reset()


def _filed_case(client) -> tuple[str, str]:
    """File one complaint and return (case_id, upload_token)."""
    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Upload Race Fixture",
            "mobile": "9000000012",
            "email": "upload.race@citizen.in",
            "city": "Chandigarh",
            "scam_type": "UPI fraud",
            "narrative": "upload race fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "uploadrace@upi",
            "amount_inr": 500,
        },
    )
    assert created.status_code == 200, created.text
    return created.json()["case_id"], created.json()["upload_token"]


def _upload(app, case_id: str, token: str, start: threading.Event, results: list[int]) -> None:
    """Send one upload on its own event loop, after the shared start signal."""

    async def one() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            start.wait()
            res = await async_client.post(
                f"/api/v1/citizen/cases/{case_id}/evidence",
                files={"file": ("race.csv", PAYLOAD, "text/csv")},
                data={"client_sha256": DIGEST, "upload_token": token},
            )
        results.append(res.status_code)

    asyncio.run(one())


def test_two_uploads_with_one_token_leave_one_winner(client, monkeypatch):
    from app.main import app
    from app.routers import citizen

    case_id, token = _filed_case(client)
    original = citizen._token_digest

    # The pause sits after the digest is computed and before it is compared, a
    # point both requests must reach for the token to be spent twice. It is a
    # scheduling aid only: the case lock under test is the real one.
    def slow_digest(value: str) -> str:
        digest = original(value)
        time.sleep(0.5)
        return digest

    monkeypatch.setattr(citizen, "_token_digest", slow_digest)

    start = threading.Event()
    results: list[int] = []
    threads = [threading.Thread(target=_upload, args=(app, case_id, token, start, results)) for _ in range(2)]
    for thread in threads:
        thread.start()
    start.set()
    for thread in threads:
        thread.join(timeout=30)

    assert not any(thread.is_alive() for thread in threads), "an upload thread did not finish"
    assert sorted(results) == [200, 403], results


def test_a_bad_token_leaves_no_blob_behind(client):
    """P07-F02: the token is checked before the blob is stored."""
    import uuid

    from app.db import EVIDENCE_DIR

    payload = f"utr,amount\n{int(uuid.uuid4().int) % 10**12:012d},77\n".encode()
    digest = hashlib.sha256(payload).hexdigest()
    case_id, _token = _filed_case(client)
    blob = EVIDENCE_DIR / digest
    if blob.exists():
        blob.chmod(0o666)
        blob.unlink()
    res = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("bad-token.csv", payload, "text/csv")},
        data={"client_sha256": digest, "upload_token": "not-the-token"},
    )
    assert res.status_code == 403, res.text
    assert not blob.exists(), "a refused upload left an orphan content-addressed blob"
