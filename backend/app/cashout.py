"""Pure helpers for person records and fiat cash-out hops.

The router stores rows; this module holds the record shape, the end-to-end
trail ordering and the small supportive scoring rule, so each can be tested
without a database. Nothing here hardcodes a case, an address or an amount.
"""

from __future__ import annotations

import json
from typing import Any

# A person role is one of the four roles the money-trail flow names.
PERSON_ROLES = ("suspect", "mule", "buyer", "exchange")
# Supportive only: a wallet linked to a named suspect, mule or buyer adds 5
# points. That alone can never reach the ELEVATED band (20) or change a tier by
# itself, so a record link supports the finding and never decides it.
PERSON_LINK_POINTS = 5
PERSON_LINK_ROLES = ("suspect", "mule", "buyer")


def json_list(value: Any) -> list[str]:
    """Read a JSON array of strings from a stored column; bad text gives []."""
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    try:
        loaded = json.loads(str(value or "[]"))
    except (TypeError, ValueError):
        return []
    if not isinstance(loaded, list):
        return []
    return [str(item) for item in loaded if str(item).strip()]


def person_to_dict(row: Any) -> dict[str, Any]:
    """Shape one stored person row for an API answer."""
    return {
        "id": row.id,
        "case_id": row.case_id,
        "name": row.name,
        "role": row.role,
        "aliases": json_list(row.aliases),
        "phones": json_list(row.phones),
        "upi_ids": json_list(row.upi_ids),
        "bank_account": row.bank_account,
        "ifsc": row.ifsc,
        "pan": row.pan,
        "fir_reference": row.fir_reference,
        "notes": row.notes,
        "linked_node_ids": json_list(row.linked_node_ids),
        "linked_edge_ids": json_list(row.linked_edge_ids),
        "created_by": row.created_by,
        "created_at": row.created_at,
    }


def hop_to_dict(row: Any) -> dict[str, Any]:
    """Shape one stored cash-out hop row for an API answer."""
    return {
        "id": row.id,
        "case_id": row.case_id,
        "from_party": row.from_party,
        "to_party": row.to_party,
        "from_node_id": row.from_node_id,
        "to_node_id": row.to_node_id,
        "from_person_id": row.from_person_id,
        "to_person_id": row.to_person_id,
        "amount": float(row.amount),
        "currency": row.currency,
        "occurred_at": row.occurred_at,
        "source_reference": row.source_reference,
        "evidence_id": row.evidence_id,
        "previous_hop_id": row.previous_hop_id,
        "created_by": row.created_by,
        "created_at": row.created_at,
    }


def trace_cashout_hops(hops: list[dict[str, Any]]) -> dict[str, Any]:
    """Order hops from the first payment to the last cash-out and report gaps.

    A hop follows the hop named by previous_hop_id. Hops with no previous link
    are starts. A previous id that is not in the case, a fork (two hops naming
    the same previous), or a cycle is reported in ``breaks``; the hops still
    appear in the answer, ordered by date where no link orders them.
    """
    by_id = {str(hop.get("id")): hop for hop in hops}
    children: dict[str, list[str]] = {}
    breaks: list[dict[str, str]] = []
    starts: list[dict[str, Any]] = []
    for hop in hops:
        previous = str(hop.get("previous_hop_id") or "")
        if not previous:
            starts.append(hop)
            continue
        if previous not in by_id:
            breaks.append({"hop_id": str(hop.get("id")), "reason": f"previous hop {previous} not found"})
            starts.append(hop)
            continue
        if previous == str(hop.get("id")):
            breaks.append({"hop_id": str(hop.get("id")), "reason": "hop names itself as previous"})
            starts.append(hop)
            continue
        children.setdefault(previous, []).append(str(hop.get("id")))
    for previous, child_ids in children.items():
        if len(child_ids) > 1:
            breaks.append({"hop_id": previous, "reason": f"more than one next hop: {', '.join(sorted(child_ids))}"})
    starts.sort(key=lambda hop: (str(hop.get("occurred_at") or ""), str(hop.get("id"))))
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    pending: list[dict[str, Any]] = list(starts)
    while pending:
        pending.sort(key=lambda hop: (str(hop.get("occurred_at") or ""), str(hop.get("id") or "")))
        current: dict[str, Any] | None = pending.pop(0)
        while current is not None:
            current_id = str(current.get("id"))
            if current_id in seen:
                breaks.append({"hop_id": current_id, "reason": "cycle in previous hop links"})
                break
            seen.add(current_id)
            ordered.append(current)
            next_ids = children.get(current_id, [])
            if not next_ids:
                break
            # A fork was already reported above. Walk each extra branch from
            # here so its hops are listed, not mistaken for a cycle.
            pending.extend(by_id[child_id] for child_id in next_ids[1:] if child_id not in seen)
            next_id = next_ids[0]
            if next_id in seen:
                breaks.append({"hop_id": next_id, "reason": "cycle in previous hop links"})
                break
            current = by_id[next_id]
    # Any hop left out sits on a cycle; report it and list it, sorted, so no record is hidden.
    for hop_id in sorted(set(by_id) - seen):
        breaks.append({"hop_id": hop_id, "reason": "cycle in previous hop links"})
        ordered.append(by_id[hop_id])
    totals: dict[str, float] = {}
    for hop in ordered:
        currency = str(hop.get("currency") or "INR")
        totals[currency] = round(totals.get(currency, 0.0) + float(hop.get("amount") or 0.0), 6)
    return {
        "hops": ordered,
        "hop_count": len(ordered),
        "chain_linked": not breaks,
        "breaks": breaks,
        "totals_by_currency": totals,
    }


def person_link_rule(wallet_id: str, persons: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """Supportive rule when a wallet is linked to a named suspect, mule or buyer.

    Only explicit linked_node_ids count; role ``exchange`` does not add points,
    because an exchange deposit is a normal cash-out point, not a person link.
    """
    if not persons:
        return None
    names = sorted(
        {
            str(person.get("name") or "")
            for person in persons
            if str(person.get("role") or "").lower() in PERSON_LINK_ROLES
            and wallet_id in (person.get("linked_node_ids") or [])
            and str(person.get("name") or "").strip()
        }
    )
    if not names:
        return None
    return {
        "rule": "Linked to named person",
        "points": PERSON_LINK_POINTS,
        "description": f"wallet is linked to suspect/mule/buyer record: {', '.join(names[:5])}",
    }
