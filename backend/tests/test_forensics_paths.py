"""Fixed-input tests for hop and risk answers: stored case, no-data and score.

Covers FF-11 for hops and risk. The dilution fixed-input cases are in
test_dilution.py and test_dilution_route.py.
"""

import pytest

from app.graph_store import get_hops, risk
from app.onchain import UNSCORED
from app.db import SessionLocal
from app.models import CaseRow
from app.routers.forensics import NEO4J_MATCH_LABELS, _neo4j_hops
from app.store import save_case

CASE_ID = "TEST-FORENSICS-PATHS"


def _store_case(case):
    """Persist a fixture case so the DB-backed reads see it."""
    save_case(case)


def _remove_case(case_id):
    """Drop a fixture case row after the test."""
    with SessionLocal() as session:
        session.query(CaseRow).filter(CaseRow.case_id == case_id).delete()
        session.commit()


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
    _store_case(case)
    try:
        yield case
    finally:
        _remove_case(CASE_ID)


def test_hops_no_data_returns_empty_with_a_reason():
    result = get_hops("WALLET_WITH_NO_CASE")
    assert result["source"] == "stored_exhibits"
    assert result["nodes"] == []
    assert result["edges"] == []
    assert result["hops"] == []
    assert "not in any stored case graph" in result["reason"]


def test_hops_from_stored_case_follow_the_edges(stored_case):
    assert stored_case["case_id"] == CASE_ID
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
    assert stored_case["case_id"] == CASE_ID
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


class _FakeNode:
    def __init__(self, nid, labels, address=None, account_number=None, name=None):
        self.id = nid
        self.labels = labels
        self._values = {"address": address, "account_number": account_number, "name": name}

    def get(self, key):
        return self._values.get(key)


class _FakeRel:
    def __init__(self, rid, start, end, **values):
        self.id = rid
        self.start_node = start
        self.end_node = end
        self._values = values

    def get(self, key):
        return self._values.get(key)


class _FakePath:
    def __init__(self, nodes, relationships):
        self.nodes = nodes
        self.relationships = relationships


class _FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, cypher, **params):
        self.queries.append((cypher, params))
        return self.rows.pop(0)


class _FakeDriver:
    def __init__(self, rows):
        self.session_obj = _FakeSession(rows)

    def session(self):
        return self.session_obj


def test_neo4j_hops_label_dedupe_and_explicit_null_block_data():
    wallet = _FakeNode(1, ["Wallet"], address="W1", name="Wallet One")
    bank = _FakeNode(2, ["Bank"], account_number="B1")
    peer = _FakeNode(3, ["Exchange"], address="E1", name="Exchange One")
    rel = _FakeRel(10, wallet, bank, tx_hash="tx1", amount=50, token="INR", timestamp="2026-01-01T00:00:00Z")
    rel2 = _FakeRel(11, peer, wallet, tx_hash="tx2", amount=25, token="INR")
    outbound_rows = [{"path": _FakePath([wallet, bank], [rel])}, {"path": _FakePath([wallet, bank], [rel])}]
    inbound_rows = [{"path": _FakePath([wallet, peer], [rel2])}]
    driver = _FakeDriver([outbound_rows, inbound_rows])

    result = _neo4j_hops(driver, "W1", hop_limit=3)

    assert result["source"] == "neo4j"
    assert result["matched_labels"] == ["Wallet"]
    assert [edge["id"] for edge in result["edges"]] == ["10", "11"]
    assert result["edges"][0]["direction"] == "outbound"
    assert result["edges"][1]["direction"] == "inbound"
    for edge in result["edges"]:
        assert "block_number" in edge and edge["block_number"] is None
        assert "confirmations" in edge and edge["confirmations"] is None
    assert result["hop_limit"] == 3 and result["inbound_hop_limit"] == 3
    assert result["nodes"][0]["type"] == "Wallet"
    queries = driver.session_obj.queries
    assert len(queries) == 2
    assert all("SENDS_TO*1..3" in cypher for cypher, _params in queries)
    assert all(params["labels"] == NEO4J_MATCH_LABELS for _cypher, params in queries)


def test_risk_scores_from_stored_case_rules(stored_case):
    assert stored_case["case_id"] == CASE_ID
    result = risk("FP_W1")
    # No mixer, bridge, critical cluster or rapid fan-out in this fixture: 0 LOW,
    # with the engine named so a reader knows where the number came from.
    assert result["source"] == "case_graph_rules"
    assert result["case_id"] == CASE_ID
    assert result["score"] == 0
    assert result["risk_level"] == "LOW"
    assert result["rule_points"] == []


def test_inbound_hops_are_traced_with_their_own_cap():
    case_id = "TEST-FORENSICS-INBOUND"
    edges = [{"id": f"in{i}", "source": f"UP{i}", "target": f"UP{i + 1}", "amount": 10, "asset": "INR"} for i in range(4)]
    _store_case(
        {
            "case_id": case_id,
            "nodes": [{"id": f"UP{i}", "type": "BankAccount", "label": f"UP{i}"} for i in range(5)],
            "edges": edges,
        }
    )
    try:
        result = get_hops("UP4", hop_limit=2)
    finally:
        _remove_case(case_id)
    inbound = [edge for edge in result["edges"] if edge.get("direction") == "inbound"]
    assert [edge["id"] for edge in inbound] == ["in3", "in2"]
    assert [edge["hop"] for edge in inbound] == [1, 2]
    assert result["inbound_hop_limit"] == 2
    assert result["hop_limit"] == 2
    assert {node["id"] for node in result["nodes"]} == {"UP2", "UP3", "UP4"}


def test_outbound_and_inbound_caps_are_independent():
    case_id = "TEST-FORENSICS-BOTH-WAYS"
    _store_case(
        {
            "case_id": case_id,
            "nodes": [{"id": n, "type": "BankAccount", "label": n} for n in ("C", "P1", "P2", "N1", "N2")],
            "edges": [
                {"id": "o1", "source": "C", "target": "N1", "amount": 10, "asset": "INR"},
                {"id": "o2", "source": "N1", "target": "N2", "amount": 10, "asset": "INR"},
                {"id": "i1", "source": "P1", "target": "C", "amount": 10, "asset": "INR"},
                {"id": "i2", "source": "P2", "target": "P1", "amount": 10, "asset": "INR"},
            ],
        }
    )
    try:
        result = get_hops("C", hop_limit=2)
    finally:
        _remove_case(case_id)
    by_dir = {
        "outbound": [e["id"] for e in result["edges"] if e["direction"] == "outbound"],
        "inbound": [e["id"] for e in result["edges"] if e["direction"] == "inbound"],
    }
    assert by_dir == {"outbound": ["o1", "o2"], "inbound": ["i1", "i2"]}


def test_risk_four_rules_sum_to_seventy_critical_on_a_full_trail():
    case_id = "TEST-FORENSICS-RULES"
    _store_case(
        {
            "case_id": case_id,
            "nodes": [
                {"id": "R_WALLET", "type": "CryptoWallet", "label": "Mule", "risk_tier": "CRITICAL"},
                {"id": "R_BRIDGE", "type": "Bridge", "label": "Bridge", "risk_tier": "CRITICAL"},
                {"id": "R_MIXER", "type": "Mixer", "label": "Mixer", "risk_tier": "CRITICAL"},
            ],
            "edges": [
                {
                    "id": "r1",
                    "source": "R_WALLET",
                    "target": "R_BRIDGE",
                    "amount": 100,
                    "asset": "USDT",
                    "timestamp": "2026-03-15T10:04:00+05:30",
                },
                {
                    "id": "r2",
                    "source": "R_WALLET",
                    "target": "R_MIXER",
                    "amount": 200,
                    "asset": "USDT",
                    "timestamp": "2026-03-15T10:05:00+05:30",
                },
            ],
        }
    )
    try:
        result = risk("R_WALLET")
        again = risk("R_WALLET")
    finally:
        _remove_case(case_id)
    assert result["overall_score"] == 70
    assert result["risk_level"] == "CRITICAL"
    assert result["score_breakdown"] == {
        "mixer_exposure": 20,
        "scam_cluster_proximity": 20,
        "bridge_traversal": 15,
        "rapid_fan_out": 15,
    }
    assert sum(item["points"] for item in result["rule_points"]) == result["overall_score"]
    assert all(isinstance(item["points"], int) and item["rule"] for item in result["rule_points"])
    # The same stored case always gives the same answer.
    assert result["rule_points"] == again["rule_points"]


def test_low_risk_has_no_rule_points(stored_case):
    assert stored_case["case_id"] == CASE_ID
    result = risk("FP_W1")
    assert result["rule_points"] == []
