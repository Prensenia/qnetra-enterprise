"""The tracer splits taint by real outflow and never counts a hop twice.

The diamond is the shape that catches a node-by-node sum: one source splits into
two paths that rejoin, so a wrong total is 200 where the source amount is 100.
"""

import pytest

from app import onchain
from app.onchain import UNSCORED, score_from_trace, trace_taint


def _diamond():
    return [
        {"id": "t1", "source": "S", "target": "A", "amount": 60, "asset": "INR", "evidence_id": "ev-1"},
        {"id": "t2", "source": "S", "target": "B", "amount": 40, "asset": "INR", "evidence_id": "ev-2"},
        {"id": "t3", "source": "A", "target": "D", "amount": 60, "asset": "INR", "evidence_id": "ev-3"},
        {"id": "t4", "source": "B", "target": "D", "amount": 40, "asset": "INR", "evidence_id": "ev-4"},
        {"id": "t5", "source": "D", "target": "E", "amount": 100, "asset": "INR", "evidence_id": "ev-5"},
    ]


def test_a_diamond_reports_the_source_amount_not_the_double():
    trace = trace_taint(_diamond(), "S", hop_limit=6)
    assert trace["totals"]["INR"] == pytest.approx(100)
    assert trace["totals"]["INR"] != pytest.approx(200)
    terminal = {t["node"]: t for t in trace["terminals"]}
    assert terminal["E"]["amount"]["INR"] == pytest.approx(100)


def test_each_edge_is_counted_once_across_the_whole_trace():
    trace = trace_taint(_diamond(), "S", hop_limit=6)
    edge_ids = [edge["id"] for hop in trace["hops"] for edge in hop["edges"]]
    assert len(edge_ids) == len(set(edge_ids)) == 5
    assert trace["edges_counted"] == 5
    # Each edge is recorded once, on the hop of the node it leaves.
    depth = {hop["node"]: hop["hop"] for hop in trace["hops"]}
    for hop in trace["hops"]:
        for edge in hop["edges"]:
            assert hop["hop"] == depth[edge["source"]]
            assert depth[edge["target"]] == hop["hop"] + 1


def test_every_hop_carries_depth_path_and_the_exhibit():
    trace = trace_taint(_diamond(), "S", hop_limit=6)
    for hop in trace["hops"]:
        assert isinstance(hop["hop"], int)
        assert hop["path"][0] == "S"
        assert hop["path"][-1] == hop["node"]
        for edge in hop["edges"]:
            assert edge["evidence_id"], edge
    e_hop = next(hop for hop in trace["hops"] if hop["node"] == "E")
    assert e_hop["hop"] == 3
    assert e_hop["path"][0] == "S" and e_hop["path"][-1] == "E"


def test_the_hop_limit_stops_the_walk_and_keeps_the_total():
    trace = trace_taint(_diamond(), "S", hop_limit=1)
    assert trace["totals"]["INR"] == pytest.approx(100)
    assert "D" not in {hop["node"] for hop in trace["hops"]}
    assert trace["edges_counted"] == 2


def test_fiat_and_crypto_totals_stay_apart():
    edges = [
        {"id": "a1", "source": "S", "target": "A", "amount": 500, "asset": "INR", "evidence_id": "ev-a1"},
        {"id": "a2", "source": "S", "target": "B", "amount": 50, "asset": "USDT", "evidence_id": "ev-a2"},
        {"id": "a3", "source": "A", "target": "C", "amount": 500, "asset": "INR", "evidence_id": "ev-a3"},
        {"id": "a4", "source": "B", "target": "C", "amount": 50, "asset": "USDT", "evidence_id": "ev-a4"},
    ]
    trace = trace_taint(edges, "S", hop_limit=4)
    assert trace["totals"] == pytest.approx({"INR": 500, "USDT": 50})


def test_trace_taint_preserves_unforwarded_mixed_assets():
    # The node receives INR and USDT, but pays out only USDT. The INR that did not
    # move has to stay as a holding, not disappear because another asset split.
    edges = [
        {"id": "m1", "source": "S", "target": "A", "amount": 100, "asset": "INR", "evidence_id": "ev-m1"},
        {"id": "m2", "source": "S", "target": "A", "amount": 50, "asset": "USDT", "evidence_id": "ev-m2"},
        {"id": "m3", "source": "A", "target": "B", "amount": 50, "asset": "USDT", "evidence_id": "ev-m3"},
    ]
    trace = trace_taint(edges, "S", hop_limit=6)
    assert trace["totals"] == pytest.approx({"INR": 100.0, "USDT": 50.0})
    held = {t["node"]: t["amount"] for t in trace["terminals"]}
    assert held["A"]["INR"] == pytest.approx(100.0)
    assert held["B"]["USDT"] == pytest.approx(50.0)


def test_a_node_with_no_stored_outflow_is_reported_with_a_reason():
    trace = trace_taint([], "S", hop_limit=3)
    assert trace["totals"] == {}
    assert trace["hops"] == []
    assert "no stored outgoing transaction" in trace["reason"]


def test_a_score_is_unscored_without_a_live_feed(monkeypatch):
    monkeypatch.setattr(onchain, "live_feed_configured", lambda: False)
    scored = score_from_trace(trace_taint(_diamond(), "S", hop_limit=6))
    assert scored["score"] == UNSCORED
    assert "no live on-chain feed" in scored["basis"]


def test_a_score_uses_the_traced_depth_when_a_feed_is_configured(monkeypatch):
    monkeypatch.setattr(onchain, "live_feed_configured", lambda: True)
    scored = score_from_trace(trace_taint(_diamond(), "S", hop_limit=6))
    assert isinstance(scored["score"], int)
    assert 0 <= scored["score"] <= 100
    assert "traced depth" in scored["basis"]
