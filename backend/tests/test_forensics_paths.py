"""Fixed-input tests for hop and risk answers: stored case, no-data and score.

Covers FF-11 for hops and risk. The dilution fixed-input cases are in
test_dilution.py and test_dilution_route.py.
"""

import pytest

from app import onchain
from app.graph_store import get_hops, risk
from app.onchain import UNSCORED
from app.store import CASES

CASE_ID = "TEST-FORENSICS-PATHS"


@pytest.fixture
def stored_case():
    case = {
        "case_id": CASE_ID,
        "nodes": [
            {"id": "FP_W1", "type": "BankAccount", "label": "FP_W1"},
            {"id": "FP_W2", "type": "BankAccount", "label": "FP_W2"},
            {"id": "FP_W3", "type": "CryptoWallet", "label": "FP_W3"},
        ],
        "edges": [
            {"id": "e1", "source": "FP_W1", "target": "FP_W2", "amount": 100, "asset": "INR"},
            {"id": "e2", "source": "FP_W2", "target": "FP_W3", "amount": 100, "asset": "INR"},
        ],
    }
    CASES[CASE_ID] = case
    try:
        yield case
    finally:
        CASES.pop(CASE_ID, None)


def test_hops_no_data_returns_empty_with_a_reason():
    result = get_hops("WALLET_WITH_NO_CASE")
    assert result["source"] == "stored_exhibits"
    assert result["nodes"] == []
    assert result["edges"] == []
    assert result["hops"] == []
    assert "not in any stored case graph" in result["reason"]


def test_hops_from_stored_case_follow_the_edges(stored_case):
    result = get_hops("FP_W1")
    assert result["source"] == "stored_exhibits"
    assert result["case_id"] == CASE_ID
    assert [n["id"] for n in result["nodes"]] == ["FP_W1", "FP_W2", "FP_W3"]
    first = result["edges"][0]
    assert first["source"] == "FP_W1" and first["target"] == "FP_W2"
    assert first["amount"] == pytest.approx(100)
    assert first["token"] == "INR"
    assert first["hop"] == 0
    assert result["edges"][1]["hop"] == 1
    assert result["totals"]["INR"] == pytest.approx(100)


def test_hops_respects_the_hop_limit(stored_case):
    result = get_hops("FP_W1", hop_limit=1)
    assert result["hop_limit"] == 1
    assert [edge["target"] for edge in result["edges"]] == ["FP_W2"]


def test_risk_no_data_is_unscored_not_zero():
    result = risk("WALLET_WITH_NO_CASE")
    assert result["source"] == "stored_exhibits"
    assert result["score"] == UNSCORED
    assert result["overall_score"] is None
    assert result["risk_level"] == "UNSCORED"
    assert "not in any stored case graph" in result["reason"]


def test_risk_without_a_live_feed_is_unscored(stored_case, monkeypatch):
    monkeypatch.setattr(onchain, "live_feed_configured", lambda: False)
    result = risk("FP_W1")
    assert result["source"] == "stored_exhibits"
    assert result["case_id"] == CASE_ID
    assert result["score"] == UNSCORED
    assert result["overall_score"] is None


def test_inbound_hops_are_traced_with_their_own_cap():
    case_id = "TEST-FORENSICS-INBOUND"
    edges = [
        {"id": f"in{i}", "source": f"UP{i}", "target": f"UP{i + 1}", "amount": 10, "asset": "INR"} for i in range(4)
    ]
    CASES[case_id] = {
        "case_id": case_id,
        "nodes": [{"id": f"UP{i}", "type": "BankAccount", "label": f"UP{i}"} for i in range(5)],
        "edges": edges,
    }
    try:
        result = get_hops("UP4", hop_limit=2)
    finally:
        CASES.pop(case_id, None)
    inbound = [edge for edge in result["edges"] if edge.get("direction") == "inbound"]
    assert [edge["id"] for edge in inbound] == ["in3", "in2"]
    assert [edge["hop"] for edge in inbound] == [1, 2]
    assert result["inbound_hop_limit"] == 2
    assert result["hop_limit"] == 2
    assert {node["id"] for node in result["nodes"]} == {"UP2", "UP3", "UP4"}


def test_outbound_and_inbound_caps_are_independent():
    case_id = "TEST-FORENSICS-BOTH-WAYS"
    CASES[case_id] = {
        "case_id": case_id,
        "nodes": [{"id": n, "type": "BankAccount", "label": n} for n in ("C", "P1", "P2", "N1", "N2")],
        "edges": [
            {"id": "o1", "source": "C", "target": "N1", "amount": 10, "asset": "INR"},
            {"id": "o2", "source": "N1", "target": "N2", "amount": 10, "asset": "INR"},
            {"id": "i1", "source": "P1", "target": "C", "amount": 10, "asset": "INR"},
            {"id": "i2", "source": "P2", "target": "P1", "amount": 10, "asset": "INR"},
        ],
    }
    try:
        result = get_hops("C", hop_limit=2)
    finally:
        CASES.pop(case_id, None)
    by_dir = {
        "outbound": [e["id"] for e in result["edges"] if e["direction"] == "outbound"],
        "inbound": [e["id"] for e in result["edges"] if e["direction"] == "inbound"],
    }
    assert by_dir == {"outbound": ["o1", "o2"], "inbound": ["i1", "i2"]}


def test_risk_with_a_live_feed_scores_from_the_fixed_hop_depth(stored_case, monkeypatch):
    monkeypatch.setattr(onchain, "live_feed_configured", lambda: True)
    result = risk("FP_W1")
    # Two stored hops give depth 2, so the fixed rule gives 20 + 10 * 2.
    assert result["overall_score"] == 40
    assert result["risk_level"] == "ELEVATED"
    assert result["score_breakdown"]["traced_hop_depth"] == 2
