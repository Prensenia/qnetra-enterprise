"""Known Indian scam-pattern library and matcher, used as supportive signals only.

Patterns live in ``data/scam_patterns.json`` with plain fields: id, name,
description, tactic tags, the facts they match and a small weight. The matcher
reads a case's graph edges, person records and cash-out hops and returns only
patterns with the exact row or field that matched. The total support is capped
(``cap`` in the data file, 10 points) so patterns can never move a LOW case into
ELEVATED, HIGH or CRITICAL by themselves. No real case, person, UPI ID, account
or transaction hash is stored here.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

PATTERN_FILE = Path(__file__).resolve().parent / "data" / "scam_patterns.json"


def _load_library() -> tuple[int, list[dict[str, Any]]]:
    """Read the pattern data file once at import; a missing or bad file stops the module."""
    data: Any = json.loads(PATTERN_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("patterns"), list):
        raise RuntimeError(f"scam pattern library is malformed: {PATTERN_FILE}")
    patterns: list[dict[str, Any]] = []
    for item in data["patterns"]:
        if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
            raise RuntimeError(f"scam pattern entry is malformed: {PATTERN_FILE}")
        patterns.append(item)
    return int(data.get("cap", 0)), patterns


SCAM_PATTERN_CAP, PATTERNS = _load_library()
_BY_ID = {str(pattern["id"]): pattern for pattern in PATTERNS}


def _num(value: Any) -> float:
    """Positive finite number, or 0 for missing, zero or bad values."""
    raw = value
    if raw is None:
        return 0.0
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return 0.0
    if number != number or number in (float("inf"), float("-inf")):
        return 0.0
    return number if number > 0 else 0.0


def _when(value: Any) -> datetime | None:
    """Parse an ISO timestamp; a value without a zone is read as UTC."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _seconds(first: datetime | None, second: datetime | None) -> float | None:
    """Absolute seconds between two timestamps; None when either is missing or zones differ."""
    if first is None or second is None:
        return None
    try:
        return abs((second - first).total_seconds())
    except TypeError:
        return None


def _asset(edge: dict[str, Any]) -> str:
    """Asset label of an edge, with the same fallback the risk engine uses."""
    return str(edge.get("asset") or edge.get("token") or edge.get("type") or "UNKNOWN")


def _status(edge: dict[str, Any], field: str) -> str:
    """Read a transfer status from a top-level edge field or its metadata."""
    metadata = edge.get("metadata")
    if isinstance(metadata, dict) and metadata.get(field) is not None:
        return str(metadata.get(field)).strip().lower()
    return str(edge.get(field) or "").strip().lower()


def _evidence(kind: str, item_id: str, field: str, value: Any) -> dict[str, Any]:
    """One concrete row or field that made a pattern match."""
    return {"kind": kind, "id": item_id, "field": field, "value": value}


def _match_many_small_inbound_credits(case: dict[str, Any], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """One account with several small same-asset credits inside the window."""
    minimum = int(facts.get("min_credits", 3))
    window = float(facts.get("window_seconds", 86400))
    share = float(facts.get("max_share_of_inflow", 0.25))
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in case.get("edges", []):
        target = str(edge.get("target") or "")
        if target and _num(edge.get("amount")) > 0:
            incoming[target].append(edge)
    for node_id in sorted(incoming):
        for asset in sorted({_asset(edge) for edge in incoming[node_id]}):
            rows = [edge for edge in incoming[node_id] if _asset(edge) == asset]
            timestamps = sorted(
                [(when, edge) for edge in rows if (when := _when(edge.get("timestamp"))) is not None],
                key=lambda item: item[0].replace(tzinfo=None),
            )
            if len(timestamps) < minimum:
                continue
            total = sum(_num(edge.get("amount")) for edge in rows)
            if total <= 0:
                continue
            for index in range(len(timestamps) - minimum + 1):
                first, last = timestamps[index][0], timestamps[index + minimum - 1][0]
                span = _seconds(first, last)
                if span is None or span > window:
                    continue
                window_edges = [item[1] for item in timestamps[index : index + minimum]]
                if all(_num(edge.get("amount")) / total <= share for edge in window_edges):
                    evidence = [_evidence("node", node_id, "incoming_credits", asset)]
                    evidence += [_evidence("edge", str(edge.get("id") or ""), "amount", _num(edge.get("amount"))) for edge in window_edges]
                    return [{"id": str(_BY_ID["many_small_inbound_credits"]["id"]), "evidence": evidence}]
    return []


def _match_rapid_pass_through_upi(case: dict[str, Any], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """An inbound edge and a nearly full same-asset onward edge to a UPI ID inside the hour."""
    max_seconds = float(facts.get("max_seconds", 3600))
    min_share = float(facts.get("min_forward_share", 0.9))
    nodes = {str(node.get("id")): node for node in case.get("nodes", []) if node.get("id")}
    outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in case.get("edges", []):
        source = str(edge.get("source") or "")
        if source:
            outgoing[source].append(edge)
    for edge_in in case.get("edges", []):
        receiver = str(edge_in.get("target") or "")
        amount_in = _num(edge_in.get("amount"))
        received = _when(edge_in.get("timestamp"))
        if not receiver or amount_in <= 0 or received is None:
            continue
        for edge_out in outgoing.get(receiver, []):
            target = str(edge_out.get("target") or "")
            if not target or _asset(edge_out) != _asset(edge_in):
                continue
            target_node = nodes.get(target, {})
            is_upi = str(target_node.get("type") or "").upper() == "UPI" or "@" in str(target_node.get("label") or "")
            if not is_upi:
                continue
            sent = _when(edge_out.get("timestamp"))
            gap = _seconds(received, sent)
            if gap is None or gap > max_seconds or sent is None or received is None or sent < received:
                continue
            if _num(edge_out.get("amount")) >= amount_in * min_share:
                evidence = [
                    _evidence("edge", str(edge_in.get("id") or ""), "amount", amount_in),
                    _evidence("edge", str(edge_out.get("id") or ""), "amount", _num(edge_out.get("amount"))),
                    _evidence("node", target, "type", "UPI"),
                    _evidence("edge", str(edge_out.get("id") or ""), "timestamp", edge_out.get("timestamp")),
                ]
                return [{"id": "rapid_pass_through_upi", "evidence": evidence}]
    return []


def _match_mule_accounts_different_names(persons: list[dict[str, Any]], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Two mule person records with different names that share a phone, UPI ID or bank account."""
    role = str(facts.get("role", "mule")).lower()
    minimum = int(facts.get("min_distinct_names", 2))
    mules = [person for person in persons if str(person.get("role") or "").lower() == role and str(person.get("name") or "").strip()]
    if len({str(person.get("name")).strip().lower() for person in mules}) < minimum:
        return []
    for field in ("phones", "upi_ids"):
        seen: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for person in mules:
            for value in person.get(field) or []:
                seen[str(value).strip().lower()].append(person)
        for value in sorted(seen):
            group = seen[value]
            names = {str(person.get("name")).strip().lower() for person in group}
            if len(names) >= minimum:
                evidence = [_evidence("person", str(person.get("id") or ""), field, value) for person in group]
                return [{"id": "mule_accounts_different_names", "evidence": evidence}]
    bank_seen: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for person in mules:
        account = str(person.get("bank_account") or "").strip().lower()
        if account:
            bank_seen[account].append(person)
    for account in sorted(bank_seen):
        group = bank_seen[account]
        if len({str(person.get("name")).strip().lower() for person in group}) >= minimum:
            evidence = [_evidence("person", str(person.get("id") or ""), "bank_account", account) for person in group]
            return [{"id": "mule_accounts_different_names", "evidence": evidence}]
    return []


def _match_new_account_big_amount(case: dict[str, Any], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """A one-in, no-out account whose incoming amount is far above the same-asset median."""
    multiple = float(facts.get("min_median_multiple", 3))
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    outgoing_nodes: set[str] = set()
    by_asset: dict[str, list[float]] = defaultdict(list)
    for edge in case.get("edges", []):
        amount = _num(edge.get("amount"))
        if amount <= 0:
            continue
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if source:
            outgoing_nodes.add(source)
        if target:
            incoming[target].append(edge)
        by_asset[_asset(edge)].append(amount)
    for node_id in sorted(incoming):
        rows = incoming[node_id]
        if len(rows) != 1 or node_id in outgoing_nodes:
            continue
        edge = rows[0]
        asset = _asset(edge)
        values = by_asset.get(asset, [])
        if len(values) < 2:
            continue
        mid = median(values)
        if mid <= 0 or _num(edge.get("amount")) < mid * multiple:
            continue
        evidence = [
            _evidence("node", node_id, "incoming_count", 1),
            _evidence("edge", str(edge.get("id") or ""), "amount", _num(edge.get("amount"))),
            _evidence("edge", str(edge.get("id") or ""), "asset", asset),
        ]
        return [{"id": "new_account_big_amount", "evidence": evidence}]
    return []


def _below_limit(amount: float, units: list[float], share: float) -> float | None:
    """Largest round unit whose top slice this amount sits in, or None."""
    best: float | None = None
    for unit in units:
        if unit <= 0:
            continue
        remainder = amount % unit
        if remainder >= unit * share and (best is None or unit > best):
            best = unit
    return best


def _match_round_amounts_under_limit(case: dict[str, Any], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Three or more same-asset edges just below a round thousand-unit limit."""
    minimum = int(facts.get("min_count", 3))
    units = [float(unit) for unit in facts.get("units", [])]
    share = float(facts.get("below_share", 0.95))
    by_asset: dict[str, list[tuple[dict[str, Any], float, float]]] = defaultdict(list)
    for edge in case.get("edges", []):
        amount = _num(edge.get("amount"))
        if amount <= 0:
            continue
        unit = _below_limit(amount, units, share)
        if unit is not None:
            by_asset[_asset(edge)].append((edge, amount, unit))
    for asset in sorted(by_asset):
        rows = by_asset[asset]
        if len(rows) < minimum:
            continue
        evidence: list[dict[str, Any]] = []
        for edge, amount, unit in rows[:minimum]:
            evidence.append(_evidence("edge", str(edge.get("id") or ""), "amount", amount))
            evidence.append(_evidence("edge", str(edge.get("id") or ""), "limit", unit))
        return [{"id": "round_amounts_under_limit", "evidence": evidence}]
    return []


def _match_failed_attempts_then_success(case: dict[str, Any], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """Two or more failed transfers before a successful one from the same source and asset."""
    minimum = int(facts.get("min_failed", 2))
    field = str(facts.get("status_field", "status"))
    failed_value = str(facts.get("failed_value", "failed")).lower()
    success_value = str(facts.get("success_value", "success")).lower()
    edges = list(case.get("edges", []))
    by_source: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for position, edge in enumerate(edges):
        source = str(edge.get("source") or "")
        if source:
            by_source[(source, _asset(edge))].append({"edge": edge, "position": position})
    for source, asset in sorted(by_source):
        rows = sorted(
            by_source[(source, asset)],
            key=lambda item: (
                _when(item["edge"].get("timestamp")) is None,
                str(item["edge"].get("timestamp") or ""),
                item["position"],
            ),
        )
        failures: list[dict[str, Any]] = []
        for item in rows:
            edge = item["edge"]
            status = _status(edge, field)
            if status == failed_value:
                failures.append(edge)
            elif status == success_value and len(failures) >= minimum:
                evidence = [_evidence("edge", str(edge.get("id") or ""), field, failed_value) for edge in failures]
                evidence.append(_evidence("edge", str(edge.get("id") or ""), field, success_value))
                evidence.append(_evidence("edge", str(edge.get("id") or ""), "asset", asset))
                return [{"id": "failed_attempts_then_success", "evidence": evidence}]
    return []


def _match_rapid_cashout_chain(hops: list[dict[str, Any]], facts: dict[str, Any]) -> list[dict[str, Any]]:
    """A linked hop that follows the previous hop within the window and keeps most of the amount."""
    max_seconds = float(facts.get("max_seconds", 86400))
    min_share = float(facts.get("min_amount_share", 0.8))
    by_id = {str(hop.get("id")): hop for hop in hops if hop.get("id")}
    for hop in sorted(hops, key=lambda item: (str(item.get("occurred_at") or ""), str(item.get("id") or ""))):
        previous = by_id.get(str(hop.get("previous_hop_id") or ""))
        if previous is None:
            continue
        if str(hop.get("currency") or "").upper() != str(previous.get("currency") or "").upper():
            continue
        gap = _seconds(_when(previous.get("occurred_at")), _when(hop.get("occurred_at")))
        if gap is None or gap > max_seconds:
            continue
        previous_amount = _num(previous.get("amount"))
        if previous_amount <= 0 or _num(hop.get("amount")) < previous_amount * min_share:
            continue
        evidence = [
            _evidence("hop", str(previous.get("id")), "occurred_at", previous.get("occurred_at")),
            _evidence("hop", str(hop.get("id")), "occurred_at", hop.get("occurred_at")),
            _evidence("hop", str(hop.get("id")), "amount", _num(hop.get("amount"))),
        ]
        return [{"id": "rapid_cashout_chain", "evidence": evidence}]
    return []


def match_scam_patterns(
    case: dict[str, Any], persons: list[dict[str, Any]] | None = None, hops: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Matched scam patterns with exact evidence, each only when real case data matches.

    The graph, person records and cash-out hops are all read. A pattern with no
    concrete evidence row or field is never returned.
    """
    person_rows = persons or []
    hop_rows = hops or []
    found: list[dict[str, Any]] = []
    for pattern in PATTERNS:
        pattern_id = str(pattern["id"])
        raw_facts = pattern.get("facts")
        facts: dict[str, Any] = raw_facts if isinstance(raw_facts, dict) else {}
        if pattern_id == "many_small_inbound_credits":
            raw = _match_many_small_inbound_credits(case, facts)
        elif pattern_id == "rapid_pass_through_upi":
            raw = _match_rapid_pass_through_upi(case, facts)
        elif pattern_id == "mule_accounts_different_names":
            raw = _match_mule_accounts_different_names(person_rows, facts)
        elif pattern_id == "new_account_big_amount":
            raw = _match_new_account_big_amount(case, facts)
        elif pattern_id == "round_amounts_under_limit":
            raw = _match_round_amounts_under_limit(case, facts)
        elif pattern_id == "failed_attempts_then_success":
            raw = _match_failed_attempts_then_success(case, facts)
        elif pattern_id == "rapid_cashout_chain":
            raw = _match_rapid_cashout_chain(hop_rows, facts)
        else:
            raw = []
        for hit in raw:
            evidence = [item for item in hit.get("evidence", []) if item.get("id") or item.get("kind") == "node"]
            if not evidence:
                continue
            found.append(
                {
                    "id": pattern_id,
                    "name": str(pattern["name"]),
                    "description": str(pattern.get("description") or ""),
                    "tactic_tags": [str(tag) for tag in pattern.get("tactic_tags", [])],
                    "weight": int(pattern.get("weight", 0)),
                    "evidence": evidence,
                }
            )
            break
    return found


def scam_pattern_support(matches: list[dict[str, Any]]) -> int:
    """Total support points from matched patterns, capped so it never decides the tier."""
    total = sum(int(match.get("weight") or 0) for match in matches)
    return min(SCAM_PATTERN_CAP, total)
