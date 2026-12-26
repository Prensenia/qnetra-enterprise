"""Deterministic proportional taint over the stored fund-flow edges.

Formula, written so a reviewer can redo the arithmetic:

    start(asset) = sum of amount(edge) over every outgoing edge of the source node
    at a node with received taint T(asset):
        total_in(asset)  = sum of amount over every unvisited outgoing edge of that asset
        share(edge)      = T(asset) * amount(edge) / total_in(asset)
        received(child) += share(edge)
    a node with no outgoing edge, or at the hop limit, holds its taint:
        total(asset)     = sum of holdings over those terminal nodes

Because every unit of taint leaves a node exactly once, the sum of the terminal
holdings equals the source amount. A diamond (S->A 60, S->B 40, A->D 60,
B->D 40, D->E 100) therefore reports 100, not the 200 a node-by-node sum gives.

A node is expanded once, at its shortest hop. An edge is followed once, so the
same transaction is never counted again on a later hop. Every hop records its
depth, its path from the source, and the evidence_id of each edge it used.
"""

from collections import deque

from .config import ETHERSCAN_API_KEY, GRAPHSENSE_URL

UNSCORED = "UNSCORED — NO LIVE ON-CHAIN FEED"


def live_feed_configured() -> bool:
    """True only when a real chain source is configured; nothing is assumed."""
    return bool(ETHERSCAN_API_KEY or GRAPHSENSE_URL)


def _asset(edge: dict) -> str:
    return str(edge.get("asset") or edge.get("token") or "UNKNOWN")


def _amount(edge: dict) -> float:
    value = edge.get("amount")
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def trace_taint(edges: list[dict], source_id: str, hop_limit: int = 6) -> dict:
    """Walk stored edges breadth-first and split the taint by real outflow.

    The hop limit is explicit, so a long peel chain stops where the caller says
    and the held taint at that boundary is still reported.
    """
    outgoing: dict[str, list[dict]] = {}
    for edge in edges:
        source = str(edge.get("source") or "")
        if source:
            outgoing.setdefault(source, []).append(edge)

    start: dict[str, float] = {}
    for edge in outgoing.get(source_id, []):
        amount = _amount(edge)
        if amount > 0:
            start[_asset(edge)] = start.get(_asset(edge), 0.0) + amount
    if not start:
        return {
            "source": source_id,
            "hop_limit": hop_limit,
            "hops": [],
            "terminals": [],
            "totals": {},
            "reason": "no stored outgoing transaction carries value from this node",
        }

    inflow: dict[str, dict[str, float]] = {source_id: dict(start)}
    depth: dict[str, int] = {source_id: 0}
    path_of: dict[str, list[str]] = {source_id: [source_id]}
    used_edges: set[str] = set()
    hops: list[dict] = []
    terminals: list[dict] = []
    queue: deque[str] = deque([source_id])

    while queue:
        node = queue.popleft()
        received = inflow.get(node, {})
        outgoing_now = [edge for edge in outgoing.get(node, []) if str(edge.get("id")) not in used_edges and _amount(edge) > 0]
        entry = {
            "hop": depth[node],
            "node": node,
            "path": path_of[node],
            "received": {asset: round(value, 6) for asset, value in received.items()},
            "edges": [],
        }
        hops.append(entry)

        if depth[node] >= hop_limit or not outgoing_now:
            terminals.append({"node": node, "hop": depth[node], "path": path_of[node], "amount": entry["received"]})
            continue

        held: dict[str, float] = {}
        for asset, received_amount in received.items():
            candidates = [edge for edge in outgoing_now if _asset(edge) == asset]
            outflow = sum(_amount(edge) for edge in candidates)
            if received_amount <= 0:
                continue
            if outflow <= 0:
                # Another asset paid out of this node, but this one did not move:
                # the taint stays here instead of vanishing from the total.
                held[asset] = held.get(asset, 0.0) + received_amount
                continue
            for edge in candidates:
                edge_id = str(edge.get("id"))
                used_edges.add(edge_id)
                share = received_amount * _amount(edge) / outflow
                child = str(edge.get("target"))
                entry["edges"].append(
                    {
                        "id": edge_id,
                        "source": node,
                        "target": child,
                        "asset": asset,
                        "amount": round(_amount(edge), 6),
                        "taint": round(share, 6),
                        "evidence_id": edge.get("evidence_id"),
                    }
                )
                if child in depth:
                    if child in queue:
                        # A second parent adds its share before the child is
                        # expanded, which is what a diamond needs to conserve.
                        inflow[child][asset] = inflow[child].get(asset, 0.0) + share
                    else:
                        # The edge points back at a node already expanded; its
                        # share cannot be spent again, so it is reported held.
                        terminals.append(
                            {
                                "node": child,
                                "hop": depth[node] + 1,
                                "path": path_of[node] + [child],
                                "amount": {asset: round(share, 6)},
                                "reason": "edge returns to a node already expanded (cycle)",
                            }
                        )
                    continue
                depth[child] = depth[node] + 1
                path_of[child] = path_of[node] + [child]
                inflow[child] = {asset: share}
                queue.append(child)
                continue
        if held:
            terminals.append(
                {
                    "node": node,
                    "hop": depth[node],
                    "path": path_of[node],
                    "amount": {asset: round(value, 6) for asset, value in held.items()},
                    "reason": "no outgoing transaction of this asset at this node",
                }
            )

    totals: dict[str, float] = {}
    for holding in terminals:
        for asset, amount in holding["amount"].items():
            totals[asset] = totals.get(asset, 0.0) + amount
    return {
        "source": source_id,
        "hop_limit": hop_limit,
        "hops": hops,
        "terminals": terminals,
        "totals": {asset: round(amount, 6) for asset, amount in totals.items()},
        "edges_counted": len(used_edges),
    }


def score_from_trace(trace: dict) -> dict:
    """Score only from a real basis: a live feed, or the traced depth it saw.

    With no chain source the honest answer is the unscored label, not a number
    that a reader would take as a measurement.
    """
    if not live_feed_configured():
        return {
            "score": UNSCORED,
            "basis": "no live on-chain feed or GraphSense endpoint is configured",
        }
    depth = max((hop["hop"] for hop in trace.get("hops", [])), default=0)
    # More layering between the victim and the money means more exposure; the
    # rule is fixed, so the same trace always gives the same number. Depth is
    # counted in edges (transfers), not addresses.
    return {
        "score": min(100, 20 + 10 * depth),
        "basis": f"traced depth of {depth} edge(s) over the stored exhibits",
    }
