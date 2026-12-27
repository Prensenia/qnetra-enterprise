from fastapi import APIRouter, Depends, Query

from ..auth import is_demo_account, require_staff
from ..db import list_cases, load_audit_rows

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


def _parse(ts):
    try:
        return __import__("datetime").datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except Exception:
        return None


def _triage_hours(cases, ledger):
    """Median hours from a citizen submission to the first officer action.

    Only pairs that actually exist are counted; with no data the answer is 0, not
    a made-up 4.2.
    """
    # P09-F01: group the ledger once instead of filtering it for every case.
    by_case: dict[object, list[dict]] = {}
    for entry in ledger:
        by_case.setdefault(entry.get("case_id"), []).append(entry)
    durations = []
    for case in cases:
        case_id = case.get("case_id")
        entries = by_case.get(case_id, [])
        submitted = next((e for e in entries if e["action"] == "CASE_SUBMITTED"), None)
        if not submitted:
            continue
        start = _parse(submitted["timestamp_utc"])
        if not start:
            continue
        candidates = [_parse(e["timestamp_utc"]) for e in entries if e["action"] in {"ANALYZE", "GENERATE_NOTICE", "EXPORT_PDF"}]
        later = sorted(t for t in candidates if t is not None and t > start)
        if later:
            durations.append((later[0] - start).total_seconds() / 3600)
    if not durations:
        return 0.0
    durations.sort()
    mid = len(durations) // 2
    median = durations[mid] if len(durations) % 2 else (durations[mid - 1] + durations[mid]) / 2
    return round(median, 2)


TIER_ORDER = {"UNSCORED": 0, "LOW": 1, "MEDIUM": 2, "ELEVATED": 3, "HIGH": 4, "CRITICAL": 5}


def _case_tier(nodes):
    """Highest tier recorded on the case nodes; UNSCORED when none is recorded.

    The queue used to mark every non-CRITICAL case HIGH, which invented a tier
    for an unscored or LOW case.
    """
    tiers = [str(n.get("risk_tier") or "UNSCORED").strip().upper() for n in nodes]
    known = [tier for tier in tiers if tier in TIER_ORDER]
    return max(known, key=lambda tier: TIER_ORDER[tier]) if known else "UNSCORED"


def _case_totals(case):
    """One case's stored asset totals, each with its own decimals."""
    raw = case.get("totals")
    if not isinstance(raw, dict):
        return {}
    return {
        str(asset): {"amount": float((entry or {}).get("amount") or 0), "decimals": (entry or {}).get("decimals")}
        for asset, entry in raw.items()
        if isinstance(entry, dict)
    }


def _traced_totals(cases):
    """Sum each asset total over the cases, keeping the asset's decimals."""
    totals = {}
    for case in cases:
        for asset, entry in _case_totals(case).items():
            item = totals.setdefault(asset, {"amount": 0.0, "decimals": entry.get("decimals")})
            item["amount"] += entry["amount"]
    return totals


def _mule_clusters(cases):
    """Count distinct nodes that are a mixer or a flagged cluster, not a constant."""
    flagged = set()
    for c in cases:
        for n in c.get("nodes", []):
            if n.get("type") in {"Mixer", "SanctionedCluster"}:
                flagged.add((c["case_id"], n["id"]))
    return len(flagged)


@router.get("/dashboard/summary")
def summary(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user=Depends(require_staff),
):
    """Aggregate dashboard numbers plus a paged bridge queue.

    P16-F03: this is a non-case aggregate read and does not write a per-case
    audit row; the VASP directory is likewise a static non-case read. The queue
    is scoped by the caller's demo mark, the same isolation as the case routes:
    a showcase session must not see real case ids, and a real officer's
    numbers must not count demo rows.
    """
    cases = list_cases(demo=is_demo_account(user))
    ledger = load_audit_rows()
    cases_sorted = sorted(cases, key=lambda c: 0 if c.get("complainant") else 1)
    bridge_queue = []
    for c in cases_sorted:
        nodes = c.get("nodes", [])
        bridge_queue.append(
            {
                "case_id": c["case_id"],
                "title": c["title"],
                "risk_tier": _case_tier(nodes),
                "totals": _case_totals(c),
                "mule_clusters": len({n["id"] for n in nodes if n.get("type") in {"Mixer", "SanctionedCluster"}}),
                "created_at": c.get("created_at"),
                "status": c.get("status", "SEEDED"),
            }
        )
    return {
        "active_investigations": len(cases),
        "traced_totals": _traced_totals(cases),
        "flagged_mule_clusters": _mule_clusters(cases),
        "median_triage_time_hours": _triage_hours(cases, ledger),
        "bridge_queue": bridge_queue[offset : offset + limit],
        "bridge_queue_total": len(bridge_queue),
        "bridge_queue_limit": limit,
        "bridge_queue_offset": offset,
    }


@router.get("/dashboard/access-report")
def access_report(user=Depends(require_staff)):
    """Who touched which case. Reads are audited from now on, so this is real.

    Scoped by the caller's demo mark: a demo session sees only demo-case
    entries (global rows name real officers, so they stay on the real view),
    and a real session never sees demo-case traffic.
    """
    demo = is_demo_account(user)
    demo_ids = {c["case_id"] for c in list_cases(demo=True)}
    rows = {}
    for e in load_audit_rows():
        case_id = str(e.get("case_id") or "")
        in_demo = case_id in demo_ids
        if in_demo != demo:
            continue
        key = (case_id, e["user_email"])
        rows[key] = rows.get(key, 0) + 1
    return {"entries": [{"case_id": k[0], "actor": k[1], "actions": v} for k, v in sorted(rows.items(), key=lambda kv: -kv[1])]}
