"""Hop and risk answers built only from the stored case graphs.

This module used to answer every wallet from a fixed demo graph, so a wallet
that no case held still returned a balanced set of hops and a score. Every
answer now comes from CASES, and a missing wallet returns empty with a reason.
"""

from .onchain import UNSCORED, score_from_trace, trace_taint
from .store import CASES

HOP_LIMIT = 3
LEGAL_DISCLAIMER = "This is an analytical lead, not a final finding of guilt."


def _case_for_wallet(wallet_id: str) -> dict | None:
    """Find the stored case that names this wallet, or None."""
    for case in CASES.values():
        if any(node.get("id") == wallet_id for node in case.get("nodes", [])):
            return case
    return None


def get_hops(wallet_id: str, hop_limit: int = HOP_LIMIT) -> dict:
    """Traced hop view for one wallet, from stored edges only."""
    case = _case_for_wallet(wallet_id)
    if case is None:
        return {
            "nodes": [],
            "edges": [],
            "hops": [],
            "totals": {},
            "source": "stored_exhibits",
            "hop_limit": hop_limit,
            "reason": "wallet is not in any stored case graph",
        }
    trace = trace_taint(case.get("edges", []), wallet_id, hop_limit=hop_limit)
    by_id = {node.get("id"): node for node in case.get("nodes", [])}
    nodes = []
    seen: set[str] = set()
    for hop in trace["hops"]:
        for node_id in [hop["node"], *[edge["target"] for edge in hop["edges"]]]:
            if node_id in by_id and node_id not in seen:
                seen.add(node_id)
                nodes.append(by_id[node_id])
    edges = []
    for hop in trace["hops"]:
        for edge in hop["edges"]:
            edges.append({**edge, "token": edge["asset"], "hop": hop["hop"]})
    return {
        "nodes": nodes,
        "edges": edges,
        "hops": trace["hops"],
        "totals": trace["totals"],
        "source": "stored_exhibits",
        "hop_limit": hop_limit,
        "case_id": case.get("case_id"),
    }


def risk(wallet_id: str) -> dict:
    """Wallet risk from the tracer: a number only with a live chain source."""
    case = _case_for_wallet(wallet_id)
    if case is None:
        return {
            "wallet_address": wallet_id,
            "overall_score": None,
            "score": UNSCORED,
            "risk_level": "UNSCORED",
            "score_breakdown": {},
            "totals": {},
            "source": "stored_exhibits",
            "reason": "wallet is not in any stored case graph",
            "legal_disclaimer": LEGAL_DISCLAIMER,
        }
    trace = trace_taint(case.get("edges", []), wallet_id, hop_limit=HOP_LIMIT)
    scored = score_from_trace(trace)
    numeric = isinstance(scored["score"], int)
    return {
        "wallet_address": wallet_id,
        "overall_score": scored["score"] if numeric else None,
        "score": scored["score"],
        "risk_level": ("CRITICAL" if scored["score"] >= 80 else "HIGH" if scored["score"] >= 60 else "ELEVATED") if numeric else "UNSCORED",
        "score_breakdown": {"traced_hop_depth": max((hop["hop"] for hop in trace["hops"]), default=0)},
        "score_basis": scored["basis"],
        "totals": trace["totals"],
        "hop_limit": HOP_LIMIT,
        "case_id": case.get("case_id"),
        "source": "stored_exhibits",
        "legal_disclaimer": LEGAL_DISCLAIMER,
    }


def dilution(initial_taint_ratio, hops):
    """Apply the proportional dilution step (received x prior ratio / (pre + received))."""
    current_ratio = initial_taint_ratio
    trace = []
    for h in hops:
        pre = h["pre_balance"]
        received = h["received_amount"]
        new_ratio = (received * current_ratio) / (pre + received) if (pre + received) else current_ratio
        trace.append({"wallet_address": h["wallet_address"], "pre_balance": pre, "received_amount": received, "new_ratio": new_ratio})
        current_ratio = new_ratio
    return {
        "initial_taint_ratio": initial_taint_ratio,
        "steps": trace,
        "final_ratio": current_ratio,
        "legal_disclaimer": LEGAL_DISCLAIMER,
    }
