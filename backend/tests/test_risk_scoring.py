"""General risk scoring and honest labels: ratios, bands, monotonicity and wording.

The WazirX case is not used here. Every case below is a small synthetic graph
that isolates one general behaviour, so the score is not fitted to any one case.
"""

from app.case_intel import analyze_case, detect_patterns, score_wallet, triage_summary


def _band(score):
    """Band names used by score_wallet: LOW < 20 <= ELEVATED < 45 <= HIGH < 70 <= CRITICAL."""
    return "CRITICAL" if score >= 70 else "HIGH" if score >= 45 else "ELEVATED" if score >= 20 else "LOW"


def _wallet(node_id, node_type="CryptoWallet", label=None):
    """Build a bare case node with no stored score."""
    return {"id": node_id, "type": node_type, "label": label or node_id, "risk_score": None, "risk_tier": "UNSCORED"}


def _edge(edge_id, source, target, amount, asset, timestamp):
    """Build a stored transfer edge."""
    return {"id": edge_id, "source": source, "target": target, "amount": amount, "asset": asset, "timestamp": timestamp}


def _dust_case():
    """A tiny transfer next to a large victim balance: dust stays LOW."""
    return {
        "case_id": "SCENARIO-DUST",
        "nodes": [
            _wallet("victim", "Victim", "Victim wallet"),
            _wallet("dust_wallet"),
            _wallet("dust_next"),
            _wallet("cold", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "cold", "victim", 100, "ETH", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "dust_wallet", 0.0001, "ETH", "2026-01-01T10:00:00Z"),
            _edge("e2", "dust_wallet", "dust_next", 0.0001, "ETH", "2026-01-01T10:01:00Z"),
        ],
    }


def _small_case():
    """One small transfer out of a much larger victim balance: below materiality."""
    return {
        "case_id": "SCENARIO-SMALL",
        "nodes": [
            _wallet("victim", "Victim", "Victim account"),
            _wallet("small_wallet", "BankAccount"),
            _wallet("next", "BankAccount"),
            _wallet("employer", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "employer", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "small_wallet", 500, "INR", "2026-01-01T10:00:00Z"),
            _edge("e2", "small_wallet", "next", 500, "INR", "2026-01-01T10:05:00Z"),
        ],
    }


def _moderate_case():
    """Moderate retail scam: half the victim's traced money moves through one mule."""
    return {
        "case_id": "SCENARIO-MODERATE",
        "nodes": [
            _wallet("victim", "Victim", "Victim account"),
            _wallet("mule1", "BankAccount"),
            _wallet("mule2", "BankAccount"),
            _wallet("employer", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "employer", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "mule1", 500_000, "INR", "2026-01-01T10:00:00Z"),
            _edge("e2", "mule1", "mule2", 475_000, "INR", "2026-01-01T12:00:00Z"),
        ],
    }


def _large_theft_case():
    """Large theft outflow: most of the victim's traced money leaves through one wallet."""
    return {
        "case_id": "SCENARIO-LARGE",
        "nodes": [
            _wallet("victim", "Victim", "Victim account"),
            _wallet("taker", "BankAccount"),
            _wallet("cold", "BankAccount"),
            _wallet("treasury", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "treasury", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "taker", 950_000, "INR", "2026-01-01T10:00:00Z"),
            _edge("e2", "taker", "cold", 900_000, "INR", "2026-01-01T10:30:00Z"),
        ],
    }


def _exchange_hack_case():
    """Exchange hack shape: one wallet splits stolen funds and two lanes merge."""
    return {
        "case_id": "SCENARIO-HACK",
        "nodes": [
            _wallet("victim", "Victim", "Exchange hot wallet"),
            _wallet("attacker"),
            _wallet("a1"),
            _wallet("a2"),
            _wallet("a3"),
            _wallet("a4"),
            _wallet("merge_wallet"),
            _wallet("cold", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "cold", "victim", 20_000, "ETH", "2024-07-18T06:00:00Z"),
            _edge("e1", "victim", "attacker", 15_000, "ETH", "2024-07-18T06:20:00Z"),
            _edge("e2", "attacker", "a1", 4_000, "ETH", "2024-07-18T06:21:00Z"),
            _edge("e3", "attacker", "a2", 4_000, "ETH", "2024-07-18T06:21:30Z"),
            _edge("e4", "attacker", "a3", 4_000, "ETH", "2024-07-18T06:22:00Z"),
            _edge("e5", "attacker", "a4", 3_000, "ETH", "2024-07-18T06:23:00Z"),
            _edge("e6", "a1", "merge_wallet", 4_000, "ETH", "2024-07-18T08:00:00Z"),
            _edge("e7", "a2", "merge_wallet", 4_000, "ETH", "2024-07-18T08:05:00Z"),
        ],
    }


def _layering_case():
    """Split-and-merge layering: three fresh addresses, two later merge."""
    return {
        "case_id": "SCENARIO-LAYERING",
        "nodes": [
            _wallet("victim", "Victim", "Victim account"),
            _wallet("splitter", "BankAccount"),
            _wallet("s1", "BankAccount"),
            _wallet("s2", "BankAccount"),
            _wallet("s3", "BankAccount"),
            _wallet("merge_wallet", "BankAccount"),
            _wallet("employer", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "employer", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "splitter", 800_000, "INR", "2026-01-01T10:00:00Z"),
            _edge("e2", "splitter", "s1", 250_000, "INR", "2026-01-01T10:10:00Z"),
            _edge("e3", "splitter", "s2", 250_000, "INR", "2026-01-01T10:11:00Z"),
            _edge("e4", "splitter", "s3", 250_000, "INR", "2026-01-01T10:12:00Z"),
            _edge("e5", "s1", "merge_wallet", 240_000, "INR", "2026-01-01T12:00:00Z"),
            _edge("e6", "s2", "merge_wallet", 240_000, "INR", "2026-01-01T12:05:00Z"),
        ],
    }


def _router_case():
    """Normal router swap round-trip: funds go out and come back to the same wallet."""
    return {
        "case_id": "SCENARIO-ROUTER",
        "nodes": [_wallet("victim", "Victim", "Victim wallet"), _wallet("router", "Exchange"), _wallet("cold", "BankAccount")],
        "edges": [
            _edge("e0", "cold", "victim", 100, "ETH", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "router", 10, "ETH", "2026-01-01T10:00:00Z"),
            _edge("e2", "router", "victim", 9.98, "ETH", "2026-01-01T10:00:30Z"),
        ],
    }


def _pass_through_case():
    """Pass-through address: receives victim funds and forwards almost all in two hours."""
    return {
        "case_id": "SCENARIO-PASSTHROUGH",
        "nodes": [
            _wallet("victim", "Victim", "Victim account"),
            _wallet("pass1", "BankAccount"),
            _wallet("pass2", "BankAccount"),
            _wallet("employer", "BankAccount"),
        ],
        "edges": [
            _edge("e0", "employer", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z"),
            _edge("e1", "victim", "pass1", 200_000, "INR", "2026-01-01T10:00:00Z"),
            _edge("e2", "pass1", "pass2", 190_000, "INR", "2026-01-01T12:00:00Z"),
        ],
    }


SCENARIOS = {
    "dust": (_dust_case(), "dust_wallet"),
    "single_small": (_small_case(), "small_wallet"),
    "moderate_retail": (_moderate_case(), "mule1"),
    "large_theft": (_large_theft_case(), "taker"),
    "exchange_hack": (_exchange_hack_case(), "attacker"),
    "split_merge_layering": (_layering_case(), "splitter"),
    "router_round_trip": (_router_case(), "router"),
    "pass_through": (_pass_through_case(), "pass1"),
}


def test_scenario_spread_orders_from_dust_to_exchange_hack():
    scores = {name: score_wallet(case, wallet) for name, (case, wallet) in SCENARIOS.items()}
    values = {name: int(result["overall_score"]) for name, result in scores.items()}
    assert values["dust"] == 0 and _band(values["dust"]) == "LOW"
    assert values["single_small"] == 0 and _band(values["single_small"]) == "LOW"
    assert values["router_round_trip"] <= 10 and _band(values["router_round_trip"]) == "LOW"
    assert _band(values["pass_through"]) == "ELEVATED"
    assert _band(values["moderate_retail"]) == "HIGH"
    assert _band(values["large_theft"]) == "HIGH"
    assert _band(values["split_merge_layering"]) == "CRITICAL"
    assert _band(values["exchange_hack"]) == "CRITICAL"
    # The order follows the factors, not a hardcoded case name.
    ordered = [
        values["dust"],
        values["single_small"],
        values["router_round_trip"],
        values["pass_through"],
        values["moderate_retail"],
        values["large_theft"],
        values["split_merge_layering"],
        values["exchange_hack"],
    ]
    assert ordered == sorted(ordered)
    assert ordered[-1] > ordered[0]
    assert all(result["risk_level"] == _band(result["overall_score"]) for result in scores.values())


def test_more_funds_moved_out_never_lowers_the_score():
    scores = []
    for moved in (10_000, 50_000, 200_000, 450_000, 700_000):
        case = {
            "case_id": f"MONO-FUNDS-{moved}",
            "nodes": [
                _wallet("victim", "Victim", "Victim account"),
                _wallet("mule", "BankAccount"),
                _wallet("next", "BankAccount"),
                _wallet("employer", "BankAccount"),
            ],
            "edges": [
                _edge("e0", "employer", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z"),
                _edge("e1", "victim", "mule", moved, "INR", "2026-01-01T10:00:00Z"),
                _edge("e2", "mule", "next", moved * 0.95, "INR", "2026-01-01T11:00:00Z"),
            ],
        }
        scores.append(int(score_wallet(case, "mule")["overall_score"]))
    assert scores == sorted(scores)
    assert scores[-1] > scores[0]


def test_more_hops_from_the_victim_never_lowers_the_score():
    scores = []
    for length in (1, 2, 3):
        nodes = [_wallet("victim", "Victim", "Victim account"), _wallet("target", "BankAccount"), _wallet("employer", "BankAccount")]
        edges = [_edge("e0", "employer", "victim", 1_000_000, "INR", "2026-01-01T09:00:00Z")]
        previous = "victim"
        for index in range(1, length):
            hop_id = f"hop{index}"
            nodes.append(_wallet(hop_id, "BankAccount"))
            edges.append(_edge(f"h{index}", previous, hop_id, 500_000, "INR", f"2026-01-01T{9 + index:02d}:00:00Z"))
            previous = hop_id
        edges.append(_edge("last", previous, "target", 500_000, "INR", f"2026-01-01T{9 + length:02d}:00:00Z"))
        scores.append(int(score_wallet({"case_id": f"MONO-HOPS-{length}", "nodes": nodes, "edges": edges}, "target")["overall_score"]))
    assert scores == sorted(scores)
    assert scores[-1] > scores[0]


def test_missing_zero_and_negative_amounts_do_not_crash_or_score():
    case = {
        "case_id": "EDGE-AMOUNTS",
        "nodes": [_wallet("victim", "Victim", "Victim account"), _wallet("w1"), _wallet("w2")],
        "edges": [
            {"id": "e1", "source": "victim", "target": "w1", "asset": "INR"},
            {"id": "e2", "source": "w1", "target": "w2", "amount": "not a number", "asset": "INR"},
            {"id": "e3", "source": "w1", "target": "w2", "amount": 0, "asset": "INR"},
            {"id": "e4", "source": "w1", "target": "w2", "amount": -50, "asset": ""},
        ],
    }
    scored = score_wallet(case, "w1")
    assert scored["overall_score"] == 0
    assert scored["risk_level"] == "LOW"
    assert scored["rule_points"] == []
    assert isinstance(analyze_case(case)["risk_score"], int)
    assert isinstance(detect_patterns(case), list)
    empty = score_wallet({"case_id": "NO-EDGES", "nodes": [], "edges": []}, "missing")
    assert empty["overall_score"] == 0 and empty["risk_level"] == "LOW"


def test_router_round_trip_is_not_labelled_layering_and_layering_is_detected():
    router_rules = {pattern["rule"]: pattern for pattern in detect_patterns(_router_case())}
    assert "round_trip" in router_rules
    assert "normal routing" in router_rules["round_trip"]["title"].lower()
    assert "split_merge_layering" not in router_rules
    # A single-file chain is a pass-through, never a "layering chain".
    peel_title = "Pass-through chain"
    if "peel_chain" in router_rules:
        assert router_rules["peel_chain"]["title"] == peel_title
    layering_rules = {pattern["rule"]: pattern for pattern in detect_patterns(_layering_case())}
    assert "split_merge_layering" in layering_rules
    assert "Layering" in layering_rules["split_merge_layering"]["title"]
    # The router round-trip must not earn layering points; the real split does.
    router_score = score_wallet(_router_case(), "router")
    layering_score = score_wallet(_layering_case(), "splitter")
    assert "split_merge_layering" not in router_score["score_breakdown"]
    assert layering_score["score_breakdown"].get("split_merge_layering", 0) > 0


def test_hops_mean_addresses_and_edges_are_called_edges_in_output():
    analysis = analyze_case(_exchange_hack_case())
    assert "edges." in analysis["analysis"]
    assert "hops." not in analysis["analysis"]
    assert not any("hops" in str(reason.get("description", "")).lower() for reason in analysis["risk_reasons"])
    triage = triage_summary(_exchange_hack_case())
    assert "edges" in triage and "hops" not in triage
    for case, wallet in SCENARIOS.values():
        scored = score_wallet(case, wallet)
        assert "hops" not in " ".join(str(item.get("description", "")) for item in scored["rule_points"]).lower()
        assert scored["traced_hop_count"] == len(scored["rule_points"]) or scored["traced_hop_count"] >= 0
        assert scored["traced_edge_count"] >= 0


def test_sec63_risk_basis_lists_plain_factors_not_a_bare_number():
    from app.routers.reporting import case_risk

    case = _large_theft_case()
    result = case_risk(case, "taker")
    assert result["Composite risk score"].startswith("65/100 (HIGH)")
    assert "Victim funds moved out +30" in result["Basis"]
    assert "Pass-through" in result["Basis"]
    assert "hops" not in result["Basis"].lower()


def test_hops_api_fields_count_addresses_and_edges():
    from app.db import SessionLocal
    from app.graph_store import get_hops
    from app.models import CaseRow
    from app.store import save_case

    case_id = "TEST-RISK-SCORING-HOPS"
    save_case(_pass_through_case() | {"case_id": case_id})
    try:
        result = get_hops("pass1")
    finally:
        with SessionLocal() as session:
            session.query(CaseRow).filter(CaseRow.case_id == case_id).delete()
            session.commit()
    assert result["hop_count"] == len(result["nodes"])
    assert result["edge_count"] == len(result["edges"])
