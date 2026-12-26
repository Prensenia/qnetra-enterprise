"""Deterministic graph intelligence: metrics, wallet rules, patterns and agent answer."""

from app.case_intel import analyze_case, detect_patterns, graph_metrics, score_wallet, triage_summary

# A small case with the same shape as the jury demo: victim -> bank -> exchange ->
# mule wallet, then split to a bridge and a mixer in one minute.
CASE = {
    "case_id": "TEST-INTEL-001",
    "nodes": [
        {"id": "victim", "type": "Victim", "risk_tier": "LOW"},
        {"id": "bank", "type": "Bank", "risk_tier": "ELEVATED"},
        {"id": "cex", "type": "Exchange", "risk_tier": "HIGH"},
        {"id": "mule", "type": "CryptoWallet", "risk_tier": "CRITICAL"},
        {"id": "bridge", "type": "Bridge", "risk_tier": "CRITICAL"},
        {"id": "mixer", "type": "Mixer", "risk_tier": "CRITICAL"},
    ],
    "edges": [
        {"id": "e1", "source": "victim", "target": "bank", "amount": 470000, "asset": "INR", "timestamp": "2026-03-15T10:00:00+05:30"},
        {"id": "e2", "source": "bank", "target": "cex", "amount": 470000, "asset": "INR", "timestamp": "2026-03-15T10:03:00+05:30"},
        {"id": "e3", "source": "cex", "target": "mule", "amount": 5200, "asset": "USDT", "timestamp": "2026-03-15T10:04:00+05:30"},
        {"id": "e4", "source": "mule", "target": "bridge", "amount": 2000, "asset": "USDT", "timestamp": "2026-03-15T10:05:00+05:30"},
        {"id": "e5", "source": "mule", "target": "mixer", "amount": 3200, "asset": "USDT", "timestamp": "2026-03-15T10:06:00+05:30"},
    ],
}


def test_wallet_score_adds_role_and_flow_rules_and_sums():
    scored = score_wallet(CASE, "mule")
    # Four role rules (70) plus pass-through of the received asset (10).
    assert scored["overall_score"] == 80
    assert scored["risk_level"] == "CRITICAL"
    assert sum(item["points"] for item in scored["rule_points"]) == scored["overall_score"]
    assert scored["source"] == "case_graph_rules"
    assert {item["rule"] for item in scored["rule_points"]} == {
        "Mixer exposure",
        "Scam-cluster proximity",
        "Cross-chain bridge",
        "Rapid fan-out",
        "Pass-through",
    }


def test_wallet_with_no_risky_path_scores_low():
    clean = {
        "case_id": "CLEAN",
        "nodes": [{"id": "a", "type": "BankAccount", "risk_tier": "LOW"}, {"id": "b", "type": "UPI", "risk_tier": "LOW"}],
        "edges": [{"id": "x", "source": "a", "target": "b", "amount": 10, "asset": "INR", "timestamp": "2026-03-15T10:00:00+05:30"}],
    }
    scored = score_wallet(clean, "a")
    assert scored["overall_score"] == 0
    assert scored["risk_level"] == "LOW"
    assert scored["score_breakdown"] == {}


def test_graph_metrics_clusters_centrality_and_shortest_cashout_path():
    metrics = graph_metrics(CASE)
    assert metrics["node_count"] == 6
    assert metrics["edge_count"] == 5
    assert metrics["cluster_count"] == 1
    assert metrics["clusters"][0]["size"] == 6
    assert metrics["shortest_cashout_path"] == ["victim", "bank", "cex", "mule", "mixer"]
    assert metrics["choke_point"]["node"] in {"cex", "mule", "bank"}
    assert metrics["choke_point_risk"]["wallet_address"] == metrics["choke_point"]["node"]
    assert any(row["node"] == "mule" for row in metrics["centrality"])


def test_patterns_are_derived_from_the_edges():
    rules = {pattern["rule"]: pattern for pattern in detect_patterns(CASE)}
    assert "mixer_exposure" in rules and "mixer" in rules["mixer_exposure"]["evidence"]
    assert "bridge_traversal" in rules and "bridge" in rules["bridge_traversal"]["evidence"]
    assert "peel_chain" in rules
    # A clean two-node case must not invent a mixer or a cycle.
    clean = {
        "case_id": "CLEAN",
        "nodes": [{"id": "a", "type": "BankAccount"}, {"id": "b", "type": "UPI"}],
        "edges": [{"id": "x", "source": "a", "target": "b", "amount": 10, "asset": "INR"}],
    }
    assert detect_patterns(clean) == []


def test_agent_analysis_only_reports_overlaps_it_is_given():
    alone = analyze_case(CASE)
    # Pattern score 60, worst-wallet rule score 100: the case score matches /api/risk.
    assert alone["risk_score"] == 100
    assert alone["risk_tier"] == "CRITICAL"
    assert sum(int(item["score"]) for item in alone["risk_reasons"]) == 100
    assert alone["correlations"] == []
    assert "No shared node with another case you can read." in alone["analysis"]
    assert alone["ai_used"] is False
    assert alone["engine"] == "deterministic_case_intel_v1"
    shared = analyze_case(CASE, [{"other_case": "CYB-OTHER", "shared_nodes": ["mule"]}])
    assert shared["correlations"][0]["other_case"] == "CYB-OTHER"
    assert "Cross-case overlap: 1 other case(s)" in shared["analysis"]


def test_pdf_risk_prints_rules_when_they_fire_and_unscored_when_they_do_not():
    from app.routers.reporting import case_risk

    risky = case_risk(CASE, "mule")
    assert risky["Composite risk score"] == "80/100 (CRITICAL)"
    assert "Mixer exposure +20" in risky["Basis"]
    clean = {
        "nodes": [{"id": "W", "type": "CryptoWallet"}],
        "edges": [{"id": "e", "source": "W", "target": "OTHER", "amount": 10, "asset": "USDT"}],
    }
    assert "UNSCORED" in case_risk(clean, "W")["Composite risk score"]


def test_triage_summary_names_only_the_case_graph():
    summary = triage_summary(
        {
            "amount_inr": 1000,
            "utrs": ["432918475612"],
            "nodes": [{"id": "VICTIM", "label": "Victim Account"}, {"id": "SUSPECT_UPI", "label": "mule@upi"}],
            "edges": [{"id": "e", "source": "VICTIM", "target": "SUSPECT_UPI", "amount": 1000, "asset": "INR"}],
        }
    )
    assert "ICICI/Paytm" not in summary
    assert "Victim Account -> mule@upi" in summary
    assert "432918475612" in summary
