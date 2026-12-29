"""Hop, risk and dilution answers built only from the stored case graphs.

This module used to answer every wallet from a fixed demo graph, so a wallet
that no case held still returned a balanced set of hops and a score. Every
answer now comes from the stored case documents in Postgres, and a missing
wallet returns empty with a reason.

The dilution formula is written here and in ``docs/TAINT.md``:

    new_ratio = (received_amount x prior_ratio) / (pre_balance + received_amount)

with the balance before receipt (``pre_balance``) treated as clean funds. The
tainted amount carried forward is ``received_amount x prior_ratio``; it does not
grow when it mixes with clean money, only its share of the balance falls.
"""

import math

from .case_intel import score_wallet
from .db import list_cases, load_case_cashout_hops, load_case_persons
from .onchain import UNSCORED, trace_taint

HOP_LIMIT = 3
LEGAL_DISCLAIMER = "This is an analytical lead, not a final finding of guilt."
DILUTION_FORMULA = "new_ratio = (received_amount x prior_ratio) / (pre_balance + received_amount)"
DILUTION_METHOD = "proportional_dilution_v1"
# One-line reason printed beside the method on every output and the dossier.
DILUTION_METHOD_REASON = "Pre-balance is treated as clean, so each receipt splits the tainted amount by the balance it joins; FIFO or LIFO would give a different ratio."


def _resolve_wallet_node(case: dict, wallet_id: str) -> str | None:
    """Node id for a wallet id or label match, or None when the case lacks it.

    Citizen intake stores a typed wallet address in the label under the
    placeholder id SUSPECT_WALLET, so an id-only match missed that graph.
    """
    target = wallet_id.strip().lower()
    if not target:
        return None
    nodes = case.get("nodes", [])
    for node in nodes:
        # Hex wallet ids are case-insensitive; a pasted EIP-55 checksummed
        # address must find the lowercase id an import stored, not miss the case.
        node_id = str(node.get("id") or "")
        if node_id.lower() == target:
            return node_id
    for node in nodes:
        if str(node.get("label") or "").strip().lower() == target:
            node_id = str(node.get("id") or "")
            if node_id:
                return node_id
    return None


def _case_for_wallet(wallet_id: str, agency: str = "") -> dict | None:
    """Find a stored case that names this wallet, preferring the caller's unit.

    N-04: taking the first case in any unit gave the owning unit a false 403 when
    another unit's case also named the wallet. A case with no unit on record
    stays visible to staff, matching access.assert_case_access; if no case is
    visible to the caller, the first match is returned so the route still
    answers 403 rather than pretending the wallet is unknown.
    """
    agency = (agency or "").strip()
    first: dict | None = None
    for case in list_cases():
        if _resolve_wallet_node(case, wallet_id) is None:
            continue
        owner = (case.get("owner_agency") or "").strip()
        if agency and (not owner or owner == agency):
            return case
        if first is None:
            first = case
    return first


def _inbound_hops(edges: list[dict], wallet_id: str, hop_limit: int) -> list[dict]:
    """Walk stored edges backwards from the wallet, one cap for this direction.

    Outgoing taint tracing never shows who paid the wallet; an examiner needs
    both sides, so inbound hops get their own depth cap and edge list.
    """
    incoming: dict[str, list[dict]] = {}
    for edge in edges:
        target = str(edge.get("target") or "")
        if target:
            incoming.setdefault(target, []).append(edge)
    hops: list[dict] = []
    frontier = [wallet_id]
    seen_edges: set[str] = set()
    seen_nodes: set[str] = {wallet_id}
    for depth in range(1, hop_limit + 1):
        next_frontier: list[str] = []
        for node in frontier:
            for edge in incoming.get(node, []):
                edge_id = str(edge.get("id"))
                if edge_id in seen_edges:
                    continue
                seen_edges.add(edge_id)
                source = str(edge.get("source") or "")
                hops.append(
                    {
                        "hop": depth,
                        "node": node,
                        "direction": "inbound",
                        "path": [wallet_id, node, source] if node != wallet_id else [wallet_id, source],
                        "edges": [{**edge, "token": edge.get("asset"), "hop": depth, "direction": "inbound"}],
                    }
                )
                if source and source not in seen_nodes:
                    seen_nodes.add(source)
                    next_frontier.append(source)
        frontier = next_frontier
        if not frontier:
            break
    return hops


def get_hops(wallet_id: str, hop_limit: int = HOP_LIMIT, agency: str = "") -> dict:
    """Traced hop view for one wallet, from stored edges only."""
    case = _case_for_wallet(wallet_id, agency)
    if case is None:
        return {
            "nodes": [],
            "edges": [],
            "hops": [],
            "hop_count": 0,
            "edge_count": 0,
            "totals": {},
            "source": "stored_exhibits",
            "hop_limit": hop_limit,
            "reason": "wallet is not in any stored case graph",
        }
    case_edges = case.get("edges", [])
    node_id = _resolve_wallet_node(case, wallet_id) or wallet_id
    trace = trace_taint(case_edges, node_id, hop_limit=hop_limit)
    inbound_hops = _inbound_hops(case_edges, node_id, hop_limit)
    by_id = {node.get("id"): node for node in case.get("nodes", [])}
    nodes = []
    seen: set[str] = set()
    for hop in trace["hops"]:
        hop["direction"] = "outbound"
        for node_id in [hop["node"], *[edge["target"] for edge in hop["edges"]]]:
            if node_id in by_id and node_id not in seen:
                seen.add(node_id)
                nodes.append(by_id[node_id])
    edges = []
    for hop in trace["hops"]:
        for edge in hop["edges"]:
            edges.append({**edge, "token": edge["asset"], "hop": hop["hop"], "direction": "outbound"})
    for hop in inbound_hops:
        for edge in hop["edges"]:
            for node_id in (edge.get("source"), edge.get("target")):
                if node_id in by_id and node_id not in seen:
                    seen.add(node_id)
                    nodes.append(by_id[node_id])
            edges.append(edge)
    return {
        "nodes": nodes,
        "edges": edges,
        "hops": trace["hops"] + inbound_hops,
        # Hops are addresses in the chain; edges are the transfers between them.
        "hop_count": len(nodes),
        "edge_count": len(edges),
        "totals": trace["totals"],
        "source": "stored_exhibits",
        "hop_limit": hop_limit,
        "inbound_hop_limit": hop_limit,
        "case_id": case.get("case_id"),
    }


def risk(wallet_id: str, agency: str = "") -> dict:
    """Wallet risk from the tracer: a number only with a live chain source."""
    case = _case_for_wallet(wallet_id, agency)
    if case is None:
        return {
            "wallet_address": wallet_id,
            "overall_score": None,
            "score": UNSCORED,
            "risk_level": "UNSCORED",
            "score_breakdown": {},
            "rule_points": [],
            "totals": {},
            "source": "stored_exhibits",
            "reason": "wallet is not in any stored case graph",
            "legal_disclaimer": LEGAL_DISCLAIMER,
        }
    node_id = _resolve_wallet_node(case, wallet_id) or wallet_id
    # Wallet addresses resolve case-insensitively, so a known-good record matches
    # in any letter case instead of depending on how the officer typed it.
    excluded_ids = {str(wallet_id).strip().lower(), str(node_id).strip().lower()}
    exclusion = next(
        (item for item in case.get("known_good", []) if str(item.get("wallet_address") or "").strip().lower() in excluded_ids),
        None,
    )
    if exclusion is not None:
        return {
            "wallet_address": wallet_id,
            "overall_score": None,
            "score": "CLEARED — KNOWN-GOOD EXCLUSION",
            "risk_level": "CLEARED",
            "score_breakdown": {},
            "rule_points": [],
            "score_basis": f"excluded: {exclusion.get('reason', 'no reason recorded')} (by {exclusion.get('author', 'unknown')} at {exclusion.get('recorded_at_utc', 'unknown')})",
            "exclusion": exclusion,
            "totals": {},
            "hop_limit": HOP_LIMIT,
            "case_id": case.get("case_id"),
            "source": "stored_exhibits",
            "legal_disclaimer": LEGAL_DISCLAIMER,
        }
    # Explainable rules over this case's own trail: no live chain measurement is
    # claimed, and every point names the node or edge that produced it.
    case_id = str(case.get("case_id") or "")
    result = score_wallet(case, node_id, hop_limit=HOP_LIMIT, persons=load_case_persons(case_id), hops=load_case_cashout_hops(case_id))
    result["wallet_address"] = wallet_id
    result["known_good"] = case.get("known_good", [])
    return result


def _finite(value, name: str) -> float:
    """Convert to a finite number or refuse the input with a clear reason."""
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def dilution(initial_taint_ratio, hops):
    """Apply the proportional dilution step hop by hop.

    Raises ValueError on an impossible input: a ratio outside 0..1, a negative
    balance or a negative receipt. No value is clamped silently, because a
    clamped number in a freeze notice would be a made-up figure.
    """
    current_ratio = _finite(initial_taint_ratio, "initial_taint_ratio")
    if current_ratio < 0 or current_ratio > 1:
        raise ValueError("initial_taint_ratio must be between 0 and 1")
    trace = []
    for index, h in enumerate(hops, 1):
        pre = _finite(h["pre_balance"], f"hop {index} pre_balance")
        received = _finite(h["received_amount"], f"hop {index} received_amount")
        if pre < 0:
            raise ValueError(f"hop {index} pre_balance must not be negative")
        if received < 0:
            raise ValueError(f"hop {index} received_amount must not be negative")
        total = pre + received
        # Tainted value arriving is received x prior ratio; mixing only changes
        # its share of the larger balance, so the amount itself is conserved.
        tainted_amount = received * current_ratio
        new_ratio = tainted_amount / total if total > 0 else current_ratio
        trace.append(
            {
                "wallet_address": h["wallet_address"],
                "pre_balance": pre,
                "received_amount": received,
                "balance_after": total,
                "new_ratio": new_ratio,
                "tainted_amount": tainted_amount,
                "free_amount": total - tainted_amount,
            }
        )
        current_ratio = new_ratio
    return {
        "initial_taint_ratio": _finite(initial_taint_ratio, "initial_taint_ratio"),
        "steps": trace,
        "final_ratio": current_ratio,
        "method": DILUTION_METHOD,
        "method_reason": DILUTION_METHOD_REASON,
        "formula": DILUTION_FORMULA,
        "assumption": "pre_balance is treated as clean funds; this is a proportional policy, not a court finding",
        "legal_disclaimer": LEGAL_DISCLAIMER,
    }
