"""Contract tests for the wave 4 fixes.

The login page stores the display name from the login answer and uses it to
prefill a citizen complaint, so the auth routes must return the name that was
saved with the account.
"""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_login_returns_the_account_display_name(client):
    """The seeded officer login carries the name saved on the user row."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@cybernautics.in", "password": "Admin@123"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body.get("name"), str)
    assert body["name"].strip()
    assert body["name"] != body["email"]


def test_register_returns_the_name_that_was_saved(client):
    """A self-registered citizen gets the same display name back in the answer."""
    email = f"wave4-{uuid.uuid4().hex[:10]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"name": "Wave Four Tester", "email": email, "password": "Wave4Test@123"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Wave Four Tester"
