"""P11-F02: the Section 63 PDF embeds a Unicode font for Indian-language text.

Helvetica with drawString cannot draw Devanagari or the rupee sign. This test
exports a real case whose title carries both and checks the bundled Noto faces
are embedded and selected for the right characters.
"""

import hashlib
import io

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

EVIDENCE = b"utr,amount\n420192830194,100000\n"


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
    from app import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture(scope="module")
def officer_token(client):
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed officer not available: {res.status_code}")
    return res.json()["access_token"]


def test_sec63_pdf_renders_devanagari_title_and_rupee_amount(client, officer_token):
    from app.routers import reporting

    created = client.post(
        "/api/v1/citizen/cases",
        json={
            "complainant_name": "Unicode Fixture",
            "mobile": "9000000004",
            "email": "unicode.sec63@citizen.in",
            "city": "Chandigarh",
            "scam_type": "ठगी मामला ₹1,00,000",
            "narrative": "unicode fixture",
            "incident_time": "2026-12-10T10:00:00+05:30",
            "victim_bank": "SBI",
            "victim_upi": "unicode@upi",
            "amount_inr": 100000,
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    case_id = body["case_id"]
    uploaded = client.post(
        f"/api/v1/citizen/cases/{case_id}/evidence",
        files={"file": ("statement.csv", io.BytesIO(EVIDENCE), "text/csv")},
        data={"client_sha256": hashlib.sha256(EVIDENCE).hexdigest(), "upload_token": body["upload_token"]},
    )
    assert uploaded.status_code == 200, uploaded.text
    res = client.post(
        "/api/report/sec63-pdf",
        json={"case_id": case_id, "io_name": "ठगी जाँच अधिकारी ₹1"},
        headers={"Authorization": f"Bearer {officer_token}"},
    )
    assert res.status_code == 200, res.text
    assert res.content.startswith(b"%PDF")
    # The bundled Noto faces are embedded instead of Helvetica.
    assert b"NotoSans" in res.content
    assert b"NotoSansDevanagari" in res.content
    assert b"Helvetica" not in res.content
    # Glyph selection sends Devanagari to the fallback face and keeps Latin, the
    # rupee sign and digits on the Latin face.
    fonts = [font for _text, font in reporting._font_runs("ठगी ₹ 1,00,000 Case", False)]
    assert reporting.FONT_DEVANAGARI in fonts
    assert reporting.FONT_LATIN in fonts
