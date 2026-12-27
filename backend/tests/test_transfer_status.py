"""Transfer status from CSV intake to the stored edge and the pattern matcher."""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app.scam_patterns import match_scam_patterns  # noqa: E402


def _edge(edge_id, status=None):
    """Build one made-up edge with an optional stored status field."""
    edge = {
        "id": edge_id,
        "source": "MADEUP_SRC",
        "target": "MADEUP_TGT",
        "amount": 500,
        "asset": "INR",
        "timestamp": "2026-01-05T10:00:00+05:30",
    }
    if status is not None:
        edge["status"] = status
    return edge


def test_pattern_reads_only_the_stored_status_field():
    """A status hidden in metadata no longer fires the pattern."""
    case = {
        "case_id": "STATUS-ONLY",
        "nodes": [],
        "edges": [_edge("f1", "failed"), _edge("f2", "failed"), _edge("s1", "success")],
    }
    matches = match_scam_patterns(case)
    assert [match["id"] for match in matches] == ["failed_attempts_then_success"]
    evidence = matches[0]["evidence"]
    assert {(item["id"], item["field"], item["value"]) for item in evidence} >= {
        ("f1", "status", "failed"),
        ("f2", "status", "failed"),
        ("s1", "status", "success"),
    }
    for edge in case["edges"]:
        edge["metadata"] = {"status": edge.pop("status")}
    assert match_scam_patterns(case) == []


def test_csv_status_is_stored_on_the_edge_and_shown_as_evidence():
    """CSV rows with failed then success reach the edge API and the risk output."""
    from fastapi.testclient import TestClient

    from app import ratelimit
    from app.main import app

    ratelimit.reset()
    with TestClient(app) as client:
        login = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
        if login.status_code != 200:
            pytest.skip(f"seed officer not available: {login.status_code}")
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        filed = client.post(
            "/api/v1/citizen/cases",
            json={
                "complainant_name": "Status Fixture",
                "mobile": "9000000099",
                "email": f"status.{uuid.uuid4().hex[:8]}@citizen.in",
                "city": "Chandigarh",
                "scam_type": "UPI fraud",
                "narrative": "made-up transfer status fixture",
                "incident_time": "2026-01-05T10:00:00+05:30",
                "victim_bank": "SBI",
                "victim_upi": "status.victim@upi",
                "amount_inr": 1000,
            },
        )
        assert filed.status_code == 200, filed.text
        case_id = filed.json()["case_id"]
        src = f"SRC_{uuid.uuid4().hex[:8]}"
        tgt = f"TGT_{uuid.uuid4().hex[:8]}"
        content = (
            "source_id,target_id,source_type,target_type,amount,asset,timestamp,status,utr\n"
            f"{src},{tgt},BankAccount,UPI,500,INR,2026-01-05T10:00:00+05:30,failed,{uuid.uuid4().hex[:12]}\n"
            f"{src},{tgt},BankAccount,UPI,500,INR,2026-01-05T10:01:00+05:30,failed,{uuid.uuid4().hex[:12]}\n"
            f"{src},{tgt},BankAccount,UPI,500,INR,2026-01-05T10:02:00+05:30,success,{uuid.uuid4().hex[:12]}\n"
        ).encode()
        ingested = client.post(
            "/api/v1/ingest/batch",
            headers=headers,
            files={"file": ("status.csv", io.BytesIO(content), "text/csv")},
            data={"case_id": case_id, "client_sha256": hashlib.sha256(content).hexdigest()},
        )
        assert ingested.status_code == 200, ingested.text
        assert ingested.json()["rows"] == 3

        graph = client.get(f"/api/v1/cases/{case_id}/graph", headers=headers).json()
        imported = [edge for edge in graph["edges"] if src in {edge["source"], edge["target"]}]
        assert sorted(edge["status"] for edge in imported) == ["failed", "failed", "success"]
        assert all(edge["decimals"] == 2 for edge in imported)

        risk = client.get(f"/api/risk/{tgt}", headers=headers)
        assert risk.status_code == 200, risk.text
        match = next(item for item in risk.json()["scam_patterns"] if item["id"] == "failed_attempts_then_success")
        evidence_ids = {item["id"] for item in match["evidence"]}
        assert evidence_ids >= {edge["id"] for edge in imported}
        assert any(item["field"] == "status" and item["value"] == "failed" for item in match["evidence"])
        assert any(item["field"] == "status" and item["value"] == "success" for item in match["evidence"])
