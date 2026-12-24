"""Explainable graph intelligence computed from the stored case graph.

Every answer here is derived from the nodes and edges of one case document.
No fixed score, no taken-from-nowhere number: each rule records the nodes or
edges it used, so an officer or examiner can check why a value came out.

Graph algorithms used are deterministic standard ones with no extra dependency:
connected components (clusters), degree and betweenness centrality, breadth-first
shortest path to a cash-out node, fan-out and structuring windows on real
timestamps and amounts, cycle detection, and a median/MAD amount outlier test.
"""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime
from statistics import median
from typing import Any

from .onchain import trace_taint

LEGAL_DISCLAIMER = "This is an analytical lead, not a final finding of guilt."

# Rule weights for one wallet, measured on its reachable subgraph in this case.
WALLET_WEIGHTS = {
    "mixer_exposure": 20,
    "scam_cluster_proximity": 20,
    "bridge_traversal": 15,
    "rapid_fan_out": 15,
}
RAPID_FAN_OUT_WINDOW_SECONDS = 120
FAN_OUT_BURST_EDGES = 3
FAN_OUT_BURST_WINDOW_SECONDS = 15 * 60
STRUCTURING_BAND = 1.10
OUTLIER_MAD_FACTOR = 3.5

CASH_OUT_PRIORITY = ("Mixer", "SanctionedCluster", "Bridge", "VASPExchange", "Exchange")

# Node ids the citizen intake gives every complaint. Matching on them would link
# unrelated complaints, so cross-case correlation ignores these placeholders.
PLACEHOLDER_NODE_IDS = {"VICTIM", "SUSPECT_UPI", "SUSPECT_WALLET", "VASP"}


def _amount(edge: dict[str, Any]) -> float:
    """Finite edge amount, or 0 when the edge carries no readable number."""
    raw = edge.get("amount")
    if raw is None:
        return 0.0
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return value if value == value and value not in (float("inf"), float("-inf")) else 0.0


def _asset(edge: dict[str, Any]) -> str:
    """Asset label of an edge, defaulting to UNKNOWN."""
    return str(edge.get("asset") or edge.get("token") or edge.get("type") or "UNKNOWN")


def _parse_time(value: Any) -> datetime | None:
    """Parse an ISO timestamp; a value without a zone is read as UTC."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _seconds_between(a: datetime, b: datetime) -> float | None:
    """Absolute seconds between two timestamps; None when zones differ."""
    try:
        return abs((b - a).total_seconds())
    except TypeError:
        return None


def _adjacency(case: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """Outgoing and incoming edge lists keyed by node id."""
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in case.get("edges", []):
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if source:
            out[source].append(edge)
        if target:
            incoming[target].append(edge)
    return out, incoming


def _reachable(start: str, out: dict[str, list[dict[str, Any]]]) -> set[str]:
    """Every node reachable from start by following stored outgoing edges."""
    seen = {start}
    queue: deque[str] = deque([start])
    while queue:
        node = queue.popleft()
        for edge in out.get(node, []):
            target = str(edge.get("target") or "")
            if target and target not in seen:
                seen.add(target)
                queue.append(target)
    return seen


def _components(node_ids: list[str], out: dict[str, list[dict[str, Any]]], incoming: dict[str, list[dict[str, Any]]]) -> list[list[str]]:
    """Connected components over undirected edges; each cluster is a sorted node list."""
    neighbours: dict[str, set[str]] = defaultdict(set)
    for node in node_ids:
        neighbours[node]
    for source, edges in out.items():
        for edge in edges:
            target = str(edge.get("target") or "")
            if target:
                neighbours[source].add(target)
                neighbours[target].add(source)
    seen: set[str] = set()
    clusters: list[list[str]] = []
    for node in node_ids:
        if node in seen:
            continue
        stack = [node]
        component: list[str] = []
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            component.append(current)
            stack.extend(neighbours[current] - seen)
        clusters.append(sorted(component))
    return clusters


def _betweenness(node_ids: list[str], out: dict[str, list[dict[str, Any]]]) -> dict[str, float]:
    """Brandes betweenness centrality over directed stored edges, normalised to 0..1.

    Choke points are nodes many paths pass through; the raw count is scaled by
    the number of possible ordered pairs so a larger case does not look riskier
    only because it has more nodes.
    """
    adjacency: dict[str, list[str]] = {node: [] for node in node_ids}
    for source, edges in out.items():
        if source in adjacency:
            for edge in edges:
                target = str(edge.get("target") or "")
                if target in adjacency:
                    adjacency[source].append(target)
    centrality = {node: 0.0 for node in node_ids}
    for source in node_ids:
        stack: list[str] = []
        predecessors: dict[str, list[str]] = {node: [] for node in node_ids}
        sigma = {node: 0.0 for node in node_ids}
        sigma[source] = 1.0
        distance = {node: -1 for node in node_ids}
        distance[source] = 0
        queue: deque[str] = deque([source])
        while queue:
            current = queue.popleft()
            stack.append(current)
            for neighbour in adjacency[current]:
                if distance[neighbour] < 0:
                    distance[neighbour] = distance[current] + 1
                    queue.append(neighbour)
                if distance[neighbour] == distance[current] + 1:
                    sigma[neighbour] += sigma[current]
                    predecessors[neighbour].append(current)
        delta = {node: 0.0 for node in node_ids}
        while stack:
            current = stack.pop()
            for previous in predecessors[current]:
                if sigma[current]:
                    delta[previous] += (sigma[previous] / sigma[current]) * (1.0 + delta[current])
            if current != source:
                centrality[current] += delta[current]
    scale = 1.0 / ((len(node_ids) - 1) * (len(node_ids) - 2)) if len(node_ids) > 2 else 1.0
    return {node: round(value * scale, 6) for node, value in centrality.items()}


def _shortest_path(start: str, targets: list[str], out: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Breadth-first path from start to the first reachable target, or empty."""
    if not start or not targets:
        return []
    target_set = set(targets)
    if start in target_set:
        return [start]
    predecessors: dict[str, str] = {}
    queue: deque[str] = deque([start])
    seen = {start}
    while queue:
        node = queue.popleft()
        for edge in out.get(node, []):
            child = str(edge.get("target") or "")
            if not child or child in seen:
                continue
            seen.add(child)
            predecessors[child] = node
            if child in target_set:
                path = [child]
                while path[-1] != start:
                    path.append(predecessors[path[-1]])
                return list(reversed(path))
            queue.append(child)
    return []


def _has_rapid_fan_out(node: str, out: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Edge ids when a node sends two or more same-asset transfers within 120 seconds."""
    by_asset: dict[str, list[tuple[datetime, dict[str, Any]]]] = defaultdict(list)
    for edge in out.get(node, []):
        when = _parse_time(edge.get("timestamp"))
        if when is not None:
            by_asset[_asset(edge)].append((when, edge))
    for rows in by_asset.values():
        rows.sort(key=lambda item: item[0].replace(tzinfo=None) if item[0].tzinfo else item[0])
        for index in range(len(rows) - 1):
            gap = _seconds_between(rows[index][0], rows[index + 1][0])
            if gap is not None and gap <= RAPID_FAN_OUT_WINDOW_SECONDS:
                return [str(rows[index][1].get("id") or ""), str(rows[index + 1][1].get("id") or "")]
    return []


def _find_cycles(node_ids: list[str], out: dict[str, list[dict[str, Any]]]) -> list[list[str]]:
    """Directed cycles found by depth-first search, capped to a handful."""
    colour: dict[str, int] = {node: 0 for node in node_ids}
    stack: list[str] = []
    found: list[list[str]] = []

    def visit(node: str) -> None:
        """Depth-first walk that records each cycle once."""
        colour[node] = 1
        stack.append(node)
        for edge in out.get(node, []):
            child = str(edge.get("target") or "")
            if child not in colour:
                continue
            if colour[child] == 0:
                visit(child)
            elif colour[child] == 1:
                start = stack.index(child)
                found.append(stack[start:] + [child])
                if len(found) >= 10:
                    return
        stack.pop()
        colour[node] = 2

    for node in node_ids:
        if colour[node] == 0:
            visit(node)
        if len(found) >= 10:
            break
    return found


def _amount_outliers(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Edges whose amount sits far above the case median for the same asset.

    Modified z-score: |x - median| > 3.5 x MAD. When MAD is zero (most amounts
    equal), an edge is flagged only when it is more than three times the median,
    which keeps the test stable on small cases.
    """
    by_asset: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in edges:
        if _amount(edge) > 0:
            by_asset[_asset(edge)].append(edge)
    outliers: list[dict[str, Any]] = []
    for asset, rows in by_asset.items():
        if len(rows) < 3:
            continue
        values = [_amount(row) for row in rows]
        mid = median(values)
        deviations = [abs(value - mid) for value in values]
        mad = median(deviations)
        for row, value in zip(rows, values):
            if mid <= 0:
                continue
            if mad > 0:
                flagged = abs(value - mid) > OUTLIER_MAD_FACTOR * mad
            else:
                flagged = value > 3 * mid
            if flagged:
                outliers.append({"edge_id": str(row.get("id") or ""), "asset": asset, "amount": value, "median": mid})
    return outliers


def _structuring_windows(out: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Three or more same-asset outgoing amounts within 10 percent of each other."""
    hits: list[dict[str, Any]] = []
    for node, edges in out.items():
        by_asset: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for edge in edges:
            if _amount(edge) > 0:
                by_asset[_asset(edge)].append(edge)
        for asset, rows in by_asset.items():
            rows.sort(key=_amount)
            for index in range(len(rows) - FAN_OUT_BURST_EDGES + 1):
                window = rows[index : index + FAN_OUT_BURST_EDGES]
                smallest = _amount(window[0])
                largest = _amount(window[-1])
                if smallest > 0 and largest <= smallest * STRUCTURING_BAND:
                    hits.append(
                        {
                            "node": node,
                            "asset": asset,
                            "edge_ids": [str(row.get("id") or "") for row in window],
                            "amounts": [_amount(row) for row in window],
                        }
                    )
                    break
    return hits


def detect_patterns(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Deterministic pattern findings, each naming the nodes or edges it used."""
    nodes = case.get("nodes", [])
    edges = case.get("edges", [])
    out, _incoming = _adjacency(case)
    node_ids = [str(node.get("id")) for node in nodes]
    patterns: list[dict[str, Any]] = []

    mixers = [str(node.get("id")) for node in nodes if node.get("type") == "Mixer"]
    if mixers:
        patterns.append(
            {
                "rule": "mixer_exposure",
                "title": "Mixer exposure",
                "description": f"{len(mixers)} mixer node(s) in the trail: {', '.join(mixers[:5])}",
                "evidence": mixers[:20],
                "severity": "high",
            }
        )
    bridges = [str(node.get("id")) for node in nodes if node.get("type") == "Bridge"]
    if bridges:
        patterns.append(
            {
                "rule": "bridge_traversal",
                "title": "Cross-chain bridge",
                "description": f"{len(bridges)} bridge node(s) move value across chains: {', '.join(bridges[:5])}",
                "evidence": bridges[:20],
                "severity": "medium",
            }
        )
    clusters = [str(node.get("id")) for node in nodes if node.get("type") == "SanctionedCluster"]
    if clusters:
        patterns.append(
            {
                "rule": "sanctioned_cluster",
                "title": "Sanctioned cluster proximity",
                "description": f"{len(clusters)} sanctioned or flagged cluster node(s): {', '.join(clusters[:5])}",
                "evidence": clusters[:20],
                "severity": "high",
            }
        )
    bursts: list[dict[str, Any]] = []
    for node, node_edges in out.items():
        timed = [(_parse_time(edge.get("timestamp")), edge) for edge in node_edges]
        timed = [(when, edge) for when, edge in timed if when is not None]
        timed.sort(key=lambda item: item[0].replace(tzinfo=None) if item[0].tzinfo else item[0])
        for index in range(len(timed) - FAN_OUT_BURST_EDGES + 1):
            first, last = timed[index][0], timed[index + FAN_OUT_BURST_EDGES - 1][0]
            gap = _seconds_between(first, last)
            if gap is not None and gap <= FAN_OUT_BURST_WINDOW_SECONDS:
                bursts.append(
                    {
                        "node": node,
                        "edge_ids": [str(item[1].get("id") or "") for item in timed[index : index + FAN_OUT_BURST_EDGES]],
                        "seconds": int(gap),
                    }
                )
                break
    if bursts:
        patterns.append(
            {
                "rule": "fan_out_burst",
                "title": "Rapid fan-out",
                "description": f"{len(bursts)} node(s) split funds across {FAN_OUT_BURST_EDGES}+ transfers inside {FAN_OUT_BURST_WINDOW_SECONDS // 60} minutes",
                "evidence": bursts[:10],
                "severity": "medium",
            }
        )
    peels: list[list[str]] = []
    for node in node_ids:
        chain = [node]
        current = node
        while len(chain) <= 12:
            next_edges = out.get(current, [])
            if len(next_edges) != 1:
                break
            edge = next_edges[0]
            target = str(edge.get("target") or "")
            if not target or target in chain:
                break
            chain.append(target)
            current = target
        if len(chain) >= 4:
            peels.append(chain)
    if peels:
        longest = max(peels, key=len)
        patterns.append(
            {
                "rule": "peel_chain",
                "title": "Layering chain",
                "description": f"Single-file pass-through chain of {len(longest) - 1} hops: {' -> '.join(longest[:8])}",
                "evidence": longest[:20],
                "severity": "medium",
            }
        )
    structuring = _structuring_windows(out)
    if structuring:
        patterns.append(
            {
                "rule": "structuring",
                "title": "Repeated similar amounts",
                "description": f"{len(structuring)} node(s) send three or more near-equal amounts, a smurfing indicator",
                "evidence": structuring[:10],
                "severity": "low",
            }
        )
    outliers = _amount_outliers(edges)
    if outliers:
        top = max(outliers, key=lambda item: item["amount"])
        patterns.append(
            {
                "rule": "amount_outlier",
                "title": "Amount outlier",
                "description": f"{len(outliers)} edge(s) far above the case median; largest {top['amount']:g} {top['asset']} against median {top['median']:g}",
                "evidence": [item["edge_id"] for item in outliers[:20]],
                "severity": "low",
            }
        )
    cycles = _find_cycles(node_ids, out)
    if cycles:
        patterns.append(
            {
                "rule": "circular_flow",
                "title": "Circular flow",
                "description": f"{len(cycles)} directed cycle(s) return value to a node already on the path",
                "evidence": cycles[:5],
                "severity": "medium",
            }
        )
    return patterns


def graph_metrics(case: dict[str, Any]) -> dict[str, Any]:
    """Clusters, centrality, choke point and the shortest path to a cash-out node."""
    nodes = case.get("nodes", [])
    edges = case.get("edges", [])
    out, incoming = _adjacency(case)
    node_ids = [str(node.get("id")) for node in nodes if node.get("id")]
    types = {str(node.get("id")): str(node.get("type") or "NODE") for node in nodes}
    components = _components(node_ids, out, incoming)
    centrality = _betweenness(node_ids, out)
    degree = {node: len(out.get(node, [])) + len(incoming.get(node, [])) for node in node_ids}
    source = next((node for node in node_ids if "victim" in types.get(node, "").lower()), node_ids[0] if node_ids else "")
    # Prefer the highest-risk sink first: mixer, then sanctioned cluster, bridge,
    # then exchange. The first reachable class gives the shortest path to it.
    path: list[str] = []
    for kind in CASH_OUT_PRIORITY:
        targets = [node for node in node_ids if types.get(node) == kind]
        path = _shortest_path(source, targets, out)
        if path:
            break
    choke_candidates = [
        node for node in node_ids if types.get(node) in {"VASPExchange", "SanctionedCluster", "Mixer", "Bridge", "Exchange"}
    ]
    # A choke point is where funds can be stopped, never the victim's own source
    # node when the case has other nodes to hold.
    choke_candidates = [node for node in choke_candidates if node != source]
    if not choke_candidates:
        choke_candidates = [node for node in node_ids if node != source] or list(node_ids)
    choke = max(
        choke_candidates,
        key=lambda node: (
            centrality.get(node, 0.0),
            sum(_amount(edge) for edge in out.get(node, [])),
            degree.get(node, 0),
        ),
        default="",
    )
    clusters = []
    for index, component in enumerate(sorted(components, key=len, reverse=True)[:20], 1):
        component_edges = [edge for edge in edges if str(edge.get("source")) in component or str(edge.get("target")) in component]
        clusters.append(
            {
                "id": f"cluster_{index}",
                "size": len(component),
                "nodes": component[:50],
                "edges": len(component_edges),
                "types": sorted({types.get(node, "NODE") for node in component}),
            }
        )
    choke_risk = score_wallet(case, choke) if choke else None
    return {
        "case_id": case.get("case_id"),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "clusters": clusters,
        "cluster_count": len(components),
        "centrality": [
            {"node": node, "betweenness": centrality.get(node, 0.0), "degree": degree.get(node, 0), "type": types.get(node, "NODE")}
            for node in sorted(node_ids, key=lambda item: (-centrality.get(item, 0.0), -degree.get(item, 0)))[:10]
        ],
        "choke_point": {"node": choke, "type": types.get(choke, "NODE"), "betweenness": centrality.get(choke, 0.0)} if choke else None,
        "choke_point_risk": choke_risk,
        "shortest_cashout_path": path,
        "patterns": detect_patterns(case),
        "source": "case_graph",
    }


def score_wallet(case: dict[str, Any], wallet_id: str, hop_limit: int = 3) -> dict[str, Any]:
    """Rule-based risk score for one wallet, from its reachable trail in this case.

    Rules are fixed and additive: mixer exposure +20, scam-cluster proximity +20
    (reachable node with a CRITICAL recorded tier or a SanctionedCluster type),
    cross-chain bridge traversal +15, rapid fan-out +15 (two or more same-asset
    outgoing transfers inside 120 seconds). Every point names the evidence used.
    """
    out, _incoming = _adjacency(case)
    nodes = {str(node.get("id")): node for node in case.get("nodes", [])}
    reachable = _reachable(wallet_id, out)
    reachable_nodes = [nodes[node] for node in reachable if node in nodes]
    own_type = str((nodes.get(wallet_id) or {}).get("type") or "")
    rules: list[dict[str, Any]] = []
    breakdown: dict[str, int] = {}

    mixer_ids = sorted(
        {
            str(node.get("id"))
            for node in reachable_nodes
            if node.get("type") == "Mixer" or node.get("id") == wallet_id and own_type == "Mixer"
        }
    )
    if mixer_ids:
        points = WALLET_WEIGHTS["mixer_exposure"]
        rules.append(
            {"rule": "Mixer exposure", "points": points, "description": f"mixer reachable from this wallet: {', '.join(mixer_ids[:5])}"}
        )
        breakdown["mixer_exposure"] = points

    cluster_ids = sorted(
        {
            str(node.get("id"))
            for node in reachable_nodes
            if node.get("type") == "SanctionedCluster" or str(node.get("risk_tier") or "").upper() == "CRITICAL"
        }
    )
    if cluster_ids:
        points = WALLET_WEIGHTS["scam_cluster_proximity"]
        rules.append(
            {
                "rule": "Scam-cluster proximity",
                "points": points,
                "description": f"critical or sanctioned nodes in the same trail: {', '.join(cluster_ids[:5])}",
            }
        )
        breakdown["scam_cluster_proximity"] = points

    bridge_ids = sorted({str(node.get("id")) for node in reachable_nodes if node.get("type") == "Bridge"})
    if bridge_ids:
        points = WALLET_WEIGHTS["bridge_traversal"]
        rules.append(
            {"rule": "Cross-chain bridge", "points": points, "description": f"bridge node in the trail: {', '.join(bridge_ids[:5])}"}
        )
        breakdown["bridge_traversal"] = points

    fan_out_edges = _has_rapid_fan_out(wallet_id, out)
    if fan_out_edges:
        points = WALLET_WEIGHTS["rapid_fan_out"]
        rules.append(
            {
                "rule": "Rapid fan-out",
                "points": points,
                "description": f"two or more outgoing transfers of one asset within {RAPID_FAN_OUT_WINDOW_SECONDS}s (edges {', '.join(fan_out_edges)})",
            }
        )
        breakdown["rapid_fan_out"] = points

    total = min(100, sum(item["points"] for item in rules))
    tier = "CRITICAL" if total >= 70 else "HIGH" if total >= 45 else "ELEVATED" if total >= 20 else "LOW"
    trace = trace_taint(case.get("edges", []), wallet_id, hop_limit=hop_limit)
    depth = max((hop["hop"] for hop in trace.get("hops", [])), default=0)
    return {
        "wallet_address": wallet_id,
        "overall_score": total,
        "score": total,
        "risk_level": tier,
        "score_breakdown": breakdown,
        "rule_points": rules,
        "score_basis": "explainable rules over the stored case graph; not a live chain balance or a finding of guilt",
        "totals": trace["totals"],
        "traced_hop_depth": depth,
        "hop_limit": hop_limit,
        "case_id": case.get("case_id"),
        "source": "case_graph_rules",
        "legal_disclaimer": LEGAL_DISCLAIMER,
    }


def analyze_case(case: dict[str, Any], overlaps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Pre-solve one case for the expert: risk, patterns, graph metrics and next action.

    Deterministic only. It never calls a model and never shows a finding that the
    graph does not contain; the same case always returns the same answer.
    """
    patterns = detect_patterns(case)
    metrics = graph_metrics(case)
    reason_points = {
        "mixer_exposure": 30,
        "sanctioned_cluster": 20,
        "bridge_traversal": 20,
        "fan_out_burst": 15,
        "peel_chain": 10,
        "circular_flow": 10,
        "structuring": 5,
        "amount_outlier": 5,
    }
    reasons = [
        {
            "rule": pattern["title"],
            "description": pattern["description"],
            "score": reason_points.get(pattern["rule"], 5),
            "evidence": pattern["evidence"],
        }
        for pattern in patterns
    ]
    edges = case.get("edges", [])
    if len(edges) >= 5 and not any(pattern["rule"] == "peel_chain" for pattern in patterns):
        reasons.append(
            {"rule": "Layering depth", "description": f"{len(edges)} hops recorded in the fund-flow graph", "score": 10, "evidence": []}
        )
    total = min(100, sum(int(reason["score"]) for reason in reasons))
    # The case score must never be lower than the worst wallet rule score on the
    # same graph, or the agent and /api/risk would give two numbers for one wallet.
    wallet_best: dict[str, Any] | None = None
    for node in case.get("nodes", []):
        node_id = str(node.get("id") or "")
        if not node_id:
            continue
        scored = score_wallet(case, node_id)
        if wallet_best is None or int(scored.get("overall_score") or 0) > int(wallet_best.get("overall_score") or 0):
            wallet_best = scored
    wallet_total = int((wallet_best or {}).get("overall_score") or 0)
    if wallet_best and wallet_total > total:
        rules_text = "; ".join(f"{item['rule']} +{item['points']}" for item in wallet_best.get("rule_points", []))
        reasons.append(
            {
                "rule": "Worst-wallet rule score",
                "description": f"{wallet_best['wallet_address']} scores {wallet_total} {wallet_best['risk_level']}: {rules_text}",
                "score": wallet_total - total,
                "evidence": [wallet_best["wallet_address"]],
            }
        )
        total = wallet_total
    tier = "CRITICAL" if total >= 70 else "HIGH" if total >= 45 else "ELEVATED" if total >= 20 else "LOW"
    choke = metrics.get("choke_point") or {}
    shared = overlaps or []
    if not edges:
        action = "Attach a bank statement or ingest transfers before analysis"
    elif any(pattern["rule"] in {"mixer_exposure", "sanctioned_cluster"} for pattern in patterns):
        action = "Generate BNSS Sec 94 notice for the cash-out choke point"
    elif any(pattern["rule"] == "bridge_traversal" for pattern in patterns):
        action = "Generate BNSS Sec 94 notice and escalate cross-border transfer under Sec 107 BNSS"
    elif shared:
        action = "Review shared entities with linked cases before issuing notice"
    else:
        action = "Review the graph trail and attach evidence before issuing notice"
    sentences = [f"Case {case.get('case_id')}: {len(case.get('nodes', []))} entities, {len(edges)} hops."]
    if choke.get("node"):
        sentences.append(f"Choke point is {choke['node']} ({choke.get('type')}, betweenness {choke.get('betweenness')}).")
    if metrics.get("shortest_cashout_path"):
        sentences.append(f"Shortest trail to a cash-out node: {' -> '.join(metrics['shortest_cashout_path'])}.")
    if patterns:
        sentences.append("Patterns: " + "; ".join(f"{item['title']} ({item['description']})" for item in patterns[:5]) + ".")
    else:
        sentences.append("No fan-out, structuring, cycle, outlier, mixer or bridge pattern fired on this graph.")
    if shared:
        sentences.append(
            f"Cross-case overlap: {len(shared)} other case(s) share {sum(len(item.get('shared_nodes', [])) for item in shared)} node(s)."
        )
    else:
        sentences.append("No shared node with another case you can read.")
    if wallet_best and int(wallet_best.get("overall_score") or 0) > 0:
        sentences.append(
            f"Worst wallet rule score: {wallet_best['wallet_address']} = {wallet_best['overall_score']}/100 {wallet_best['risk_level']}."
        )
    sentences.append(
        f"Suggested action: {action}. Scoring and patterns are deterministic rules over stored exhibits, not a finding of guilt."
    )
    return {
        "case_id": case.get("case_id"),
        "risk_score": total,
        "risk_tier": tier,
        "risk_reasons": reasons,
        "wallet_risk": wallet_best,
        "clusters": metrics["clusters"],
        "cluster_count": metrics["cluster_count"],
        "patterns": patterns,
        "choke_point": choke.get("node"),
        "choke_point_detail": choke,
        "shortest_cashout_path": metrics["shortest_cashout_path"],
        "centrality": metrics["centrality"],
        "correlations": shared,
        "suggested_action": action,
        "analysis": " ".join(sentences),
        "engine": "deterministic_case_intel_v1",
        "ai_used": False,
    }


def triage_summary(case: dict[str, Any]) -> str:
    """One factual triage line for a citizen complaint, built only from its own graph."""
    nodes = case.get("nodes", [])
    edges = case.get("edges", [])
    labels = []
    for node in nodes:
        label = str(node.get("label") or node.get("id") or "")
        if label and label not in labels:
            labels.append(label)
    utrs = [str(item) for item in case.get("utrs") or [] if item and not str(item).startswith("UNKNOWN")]
    parts = [
        f"Q-Sahayak triage: {len(nodes)} entities, {len(edges)} hops, INR {case.get('amount_inr', 0)}",
    ]
    if utrs:
        parts.append(f"UTRs {', '.join(utrs[:5])}")
    if labels:
        parts.append("Trail: " + " -> ".join(labels[:6]))
    patterns = [pattern["title"] for pattern in detect_patterns(case)]
    parts.append("Patterns: " + (", ".join(patterns) if patterns else "none fired on intake graph"))
    return "; ".join(parts)
