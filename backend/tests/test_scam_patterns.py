"""Scam-pattern library, matcher, capped supportive scoring and API output."""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app.case_intel import analyze_case, score_wallet  # noqa: E402
from app.scam_patterns import (  # noqa: E402
    PATTERNS,
    SCAM_PATTERN_CAP,
    match_scam_patterns,
    scam_pattern_support,
)

CASE_BODY = {
    "complainant_name": "Pattern Fixture",
    "mobile": "9000000077",
    "email": "pattern.fixture@citizen.in",
    "city": "Chandigarh",
    "scam_type": "UPI fraud",
    "narrative": "made-up scam pattern fixture",
    "incident_time": "2026-12-12T10:00:00+05:30",
    "victim_bank": "SBI",
    "victim_upi": "madeup.victim@upi",
    "suspect_upi": "madeup.receiver@upi",
    "amount_inr": 9500,
}


def _edge(edge_id, source, target, amount, asset, timestamp, **extra):
    """Build one made-up case edge with optional extra fields."""
    edge = {"id": edge_id, "source": source, "target": target, "amount": amount, "asset": asset, "timestamp": timestamp}
    edge.update(extra)
    return edge


def _node(node_id, node_type="BankAccount", label=None):
    """Build one made-up case node."""
    return {"id": node_id, "type": node_type, "label": label or node_id}


def _all_patterns_case():
    """Made-up case that matches all seven patterns at once."""
    return {
        "case_id": "PATTERN-ALL",
        "nodes": [
            _node("ACC_01"),
            _node("ACC_02"),
            _node("ACC_03"),
            _node("UPI_01", "UPI", "buyer.one@madeup"),
            _node("NEW_ACC"),
            _node("FAIL_SRC"),
            _node("ROUND_A"),
            _node("ROUND_B"),
            _node("OUT_A"),
            _node("OUT_B"),
        ],
        "edges": [
            # many small inbound credits to ACC_01
            _edge("small_0", "OUT_A", "ACC_01", 1000, "INR", "2026-01-01T09:00:00+05:30"),
            _edge("small_1", "OUT_A", "ACC_01", 100, "INR", "2026-01-01T10:00:00+05:30"),
            _edge("small_2", "OUT_A", "ACC_01", 100, "INR", "2026-01-01T10:05:00+05:30"),
            _edge("small_3", "OUT_A", "ACC_01", 100, "INR", "2026-01-01T10:10:00+05:30"),
            # rapid pass-through to a UPI ID
            _edge("pass_in", "OUT_A", "ACC_02", 5000, "INR", "2026-01-02T10:00:00+05:30"),
            _edge("pass_out", "ACC_02", "UPI_01", 4800, "INR", "2026-01-02T10:20:00+05:30"),
            # new account receiving a big amount against the same-asset median
            _edge("big_base_1", "OUT_A", "ACC_03", 100, "INR", "2026-01-03T10:00:00+05:30"),
            _edge("big_base_2", "OUT_B", "ROUND_B", 100, "INR", "2026-01-03T10:01:00+05:30"),
            _edge("big_in", "OUT_B", "NEW_ACC", 9000, "INR", "2026-01-03T10:02:00+05:30"),
            # round amounts just under a limit
            _edge("round_1", "OUT_A", "ROUND_A", 9900, "INR", "2026-01-04T10:00:00+05:30"),
            _edge("round_2", "OUT_B", "ROUND_B", 9950, "INR", "2026-01-04T10:10:00+05:30"),
            _edge("round_3", "OUT_A", "ROUND_A", 9980, "INR", "2026-01-04T11:00:00+05:30"),
            # failed attempts then a success
            _edge("fail_1", "FAIL_SRC", "ACC_03", 500, "INR", "2026-01-05T10:00:00+05:30", metadata={"status": "failed"}),
            _edge("fail_2", "FAIL_SRC", "ACC_03", 500, "INR", "2026-01-05T10:01:00+05:30", metadata={"status": "failed"}),
            _edge("ok_1", "FAIL_SRC", "ACC_03", 500, "INR", "2026-01-05T10:02:00+05:30", metadata={"status": "success"}),
        ],
    }


def _all_patterns_persons():
    """Two mule person records with different names sharing one phone."""
    return [
        {"id": "p1", "name": "Made Up One", "role": "mule", "phones": ["9000000077"], "upi_ids": [], "bank_account": None},
        {"id": "p2", "name": "Made Up Two", "role": "mule", "phones": ["9000000077"], "upi_ids": [], "bank_account": None},
    ]


def _all_patterns_hops():
    """Two linked cash-out hops within one day keeping most of the amount."""
    return [
        {"id": "h1", "amount": 20000, "currency": "INR", "occurred_at": "2026-01-06T10:00:00+05:30", "previous_hop_id": None},
        {"id": "h2", "amount": 18000, "currency": "INR", "occurred_at": "2026-01-06T10:40:00+05:30", "previous_hop_id": "h1"},
    ]


def test_pattern_library_has_plain_fields_and_safe_cap():
    assert SCAM_PATTERN_CAP < 20
    assert len(PATTERNS) >= 6
    ids = set()
    for pattern in PATTERNS:
        assert pattern["id"] not in ids
        ids.add(pattern["id"])
        assert pattern["name"] and pattern["description"]
        assert isinstance(pattern["tactic_tags"], list) and pattern["tactic_tags"]
        assert isinstance(pattern["facts"], dict) and pattern["facts"]
        assert isinstance(pattern["weight"], int) and 0 < pattern["weight"] <= SCAM_PATTERN_CAP
    # No real identifiers or long hashes are stored in the library.
    text = str(PATTERNS).lower()
    for marker in ("wazirx", "0x", "@ok", "sbi", "hdfc"):
        assert marker not in text


def test_each_pattern_matches_only_with_concrete_evidence():
    case = _all_patterns_case()
    persons = _all_patterns_persons()
    hops = _all_patterns_hops()
    matches = match_scam_patterns(case, persons, hops)
    by_id = {match["id"]: match for match in matches}
    assert set(by_id) == {pattern["id"] for pattern in PATTERNS}
    expected_ids = {
        "many_small_inbound_credits": {"small_1", "small_2", "small_3"},
        "rapid_pass_through_upi": {"pass_in", "pass_out", "UPI_01"},
        "mule_accounts_different_names": {"p1", "p2"},
        "new_account_big_amount": {"NEW_ACC", "big_in"},
        "round_amounts_under_limit": {"round_1", "round_2", "round_3"},
        "failed_attempts_then_success": {"fail_1", "fail_2", "ok_1"},
        "rapid_cashout_chain": {"h1", "h2"},
    }
    for pattern_id, match in by_id.items():
        assert match["name"] and match["tactic_tags"] and match["weight"] > 0
        assert match["evidence"], pattern_id
        found_ids = {str(item["id"]) for item in match["evidence"]}
        assert expected_ids[pattern_id] <= found_ids, (pattern_id, found_ids)
        for item in match["evidence"]:
            assert item["kind"] in {"edge", "node", "person", "hop"}
            assert item["id"] and item["field"]
        if pattern_id == "mule_accounts_different_names":
            assert all(item["field"] == "phones" for item in match["evidence"])
        if pattern_id == "round_amounts_under_limit":
            assert any(item["field"] == "limit" for item in match["evidence"])


def test_a_plain_case_has_no_pattern_match_and_no_points():
    case = {
        "case_id": "PATTERN-NONE",
        "nodes": [_node("V", "Victim", "Victim account"), _node("B1"), _node("B2")],
        "edges": [
            _edge("e1", "V", "B1", 1200, "INR", "2026-02-01T10:00:00+05:30"),
            _edge("e2", "B1", "B2", 300, "INR", "2026-02-01T12:00:00+05:30"),
        ],
    }
    assert match_scam_patterns(case) == []
    scored = score_wallet(case, "B1")
    assert "scam_pattern_support" not in scored["score_breakdown"]
    assert scored["scam_patterns"] == []


def test_patterns_are_capped_and_stay_below_elevated_alone():
    case = _all_patterns_case()
    persons = _all_patterns_persons()
    hops = _all_patterns_hops()
    matches = match_scam_patterns(case, persons, hops)
    assert sum(match["weight"] for match in matches) > SCAM_PATTERN_CAP
    assert scam_pattern_support(matches) == SCAM_PATTERN_CAP
    # Wallet not in the graph: only the pattern support can score.
    scored = score_wallet(case, "WALLET_NOT_IN_GRAPH", persons=persons, hops=hops)
    assert scored["overall_score"] == SCAM_PATTERN_CAP
    assert scored["score_breakdown"] == {"scam_pattern_support": SCAM_PATTERN_CAP}
    assert scored["risk_level"] == "LOW"
    assert scored["overall_score"] < 20
    assert len(scored["scam_patterns"]) == len(PATTERNS)
    assert scored["rule_points"][0]["rule"] == "Scam pattern support"


def test_analyze_case_reports_patterns_and_stays_low():
    case = {
        "case_id": "PATTERN-ANALYZE",
        "nodes": [_node("SRC_A"), _node("SRC_B"), _node("SRC_C"), _node("DST_A"), _node("DST_B"), _node("DST_C")],
        "edges": [
            _edge("r1", "SRC_A", "DST_A", 9900, "INR", "2026-02-02T10:00:00+05:30"),
            _edge("r2", "SRC_B", "DST_B", 9950, "INR", "2026-02-02T11:00:00+05:30"),
            _edge("r3", "SRC_C", "DST_C", 9980, "INR", "2026-02-02T12:00:00+05:30"),
        ],
    }
    result = analyze_case(case)
    assert result["risk_score"] == 2
    assert result["risk_tier"] == "LOW"
    assert [match["id"] for match in result["scam_patterns"]] == ["round_amounts_under_limit"]
    assert result["scam_patterns"][0]["weight"] == 2
    assert result["scam_patterns"][0]["evidence"]


def test_section63_case_risk_matches_the_risk_answer():
    from app.routers.reporting import case_risk

    case = {
        "case_id": "PATTERN-PDF",
        "nodes": [_node("SRC_A"), _node("SRC_B"), _node("SRC_C"), _node("DST_A"), _node("DST_B"), _node("DST_C")],
        "edges": [
            _edge("r1", "SRC_A", "DST_A", 9900, "INR", "2026-02-02T10:00:00+05:30"),
            _edge("r2", "SRC_B", "DST_B", 9950, "INR", "2026-02-02T11:00:00+05:30"),
            _edge("r3", "SRC_C", "DST_C", 9980, "INR", "2026-02-02T12:00:00+05:30"),
        ],
    }
    scored = score_wallet(case, "DST_A")
    printed = case_risk(case, "DST_A")
    assert printed["Composite risk score"] == f"{scored['overall_score']}/100 ({scored['risk_level']})"
    assert "Scam pattern support +2" in printed["Basis"]
    assert "Round amounts just under a limit" in printed["Basis"]


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


def _login(client) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": "admin@cybernautics.in", "password": "Admin@123"})
    if res.status_code != 200:
        pytest.skip(f"seed account unavailable: {res.status_code}")
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_risk_and_analysis_api_show_matched_patterns(client):
    from app.db import SessionLocal
    from app.models import CasePersonRow, CashoutHopRow

    headers = _login(client)
    created = client.post(
        "/api/v1/citizen/cases",
        json={**CASE_BODY, "email": f"pattern.{uuid.uuid4().hex[:8]}@citizen.in"},
    )
    assert created.status_code == 200, created.text
    case_id = str(created.json()["case_id"])
    try:
        # Ingest one row with a unique wallet node id so /api/risk resolves this case.
        wallet = f"0x{uuid.uuid4().hex[:20]}"
        content = (
            "source_id,target_id,source_type,target_type,amount,asset,timestamp,utr\n"
            f"SRC_PATTERN_{wallet},{wallet},BankAccount,CryptoWallet,100,INR,2026-01-05T10:00:00+05:30,{uuid.uuid4().hex[:12]}\n"
        ).encode()
        ingested = client.post(
            "/api/v1/ingest/batch",
            headers=headers,
            files={"file": ("pattern.csv", io.BytesIO(content), "text/csv")},
            data={"case_id": case_id, "client_sha256": hashlib.sha256(content).hexdigest()},
        )
        assert ingested.status_code == 200, ingested.text
        first = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={
                "from_party": "Victim bank",
                "to_party": "Receiver UPI",
                "amount": 20000,
                "occurred_at": "2026-01-06T10:00:00+05:30",
                "source_reference": "made-up statement row 1",
            },
            headers=headers,
        )
        assert first.status_code == 200, first.text
        second = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={
                "from_party": "Receiver UPI",
                "to_party": "Exchange desk",
                "amount": 18000,
                "occurred_at": "2026-01-06T10:40:00+05:30",
                "source_reference": "made-up txn id 2",
                "previous_hop_id": first.json()["id"],
            },
            headers=headers,
        )
        assert second.status_code == 200, second.text

        risk = client.get(f"/api/risk/{wallet}", headers=headers)
        assert risk.status_code == 200, risk.text
        risk_body = risk.json()
        assert risk_body["risk_level"] == "LOW"
        assert risk_body["overall_score"] < 20
        assert risk_body["score_breakdown"]["scam_pattern_support"] == 2
        match = next(item for item in risk_body["scam_patterns"] if item["id"] == "rapid_cashout_chain")
        assert match["name"] == "Rapid linked cash-out hops"
        assert match["weight"] == 2
        assert {item["id"] for item in match["evidence"]} >= {first.json()["id"], second.json()["id"]}

        analysis = client.post(f"/api/v1/analyze/{case_id}", headers=headers)
        assert analysis.status_code == 200, analysis.text
        body = analysis.json()
        assert body["risk_tier"] == "LOW"
        assert any(item["id"] == "rapid_cashout_chain" and item["weight"] == 2 and item["evidence"] for item in body["scam_patterns"])
    finally:
        with SessionLocal() as session:
            session.query(CashoutHopRow).filter(CashoutHopRow.case_id == case_id).delete(synchronize_session=False)
            session.query(CasePersonRow).filter(CasePersonRow.case_id == case_id).delete(synchronize_session=False)
            session.commit()
