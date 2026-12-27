import hashlib
import hmac
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from ..access import assert_case_access as _assert_case_access
from ..audit import GENESIS, verify_anchors, verify_chain
from ..auth import get_current_user, require_staff, require_writer
from ..case_intel import PLACEHOLDER_NODE_IDS, graph_metrics
from ..config import AUDIT_HMAC_KEY
from ..db import (
    SessionLocal,
    load_audit_rows,
    load_case_cashout_hops,
    load_case_persons,
    load_chain_anchors,
    load_evidence_blob,
    shared_node_cases,
)
from ..models import EvidenceFile
from ..net import client_ip as resolve_client_ip
from ..store import add_audit

router = APIRouter(prefix="/api/v1", tags=["cases"])

DISCLAIMER = "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023."

# Client data must never reach a response header or a filename unchecked.
_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(value: str) -> str:
    return _SAFE_ID.sub("_", str(value or "case"))[:80]


def _client_ip(request: Request | None) -> str:
    return resolve_client_ip(request) if request is not None else ""


@router.get("/cases/{case_id}/graph")
def get_graph(case_id: str, request: Request, user=Depends(get_current_user)):
    case = _assert_case_access(case_id, user)
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "READ_CASE_GRAPH",
        "graph opened",
        client_ip=_client_ip(request),
    )
    return {"case_id": case_id, "nodes": case["nodes"], "edges": case["edges"], "totals": case.get("totals") or {}}


@router.get("/cases/{case_id}/graph/analytics")
def get_graph_analytics(case_id: str, request: Request, user=Depends(get_current_user)):
    """Clusters, centrality, choke point, shortest cash-out path and patterns of one case."""
    case = _assert_case_access(case_id, user)
    result = graph_metrics(case, persons=load_case_persons(case_id), hops=load_case_cashout_hops(case_id))
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "READ_GRAPH_INTEL",
        f"nodes={result['node_count']} edges={result['edge_count']} patterns={len(result['patterns'])}",
        client_ip=_client_ip(request),
    )
    return result


@router.get("/cases/{case_id}/audit")
def get_audit(
    case_id: str,
    limit: int = Query(200, ge=1, le=1000),
    user=Depends(require_staff),
):
    """Audit rows for one case, for staff only.

    F-03: this route answered a citizen token with officer email, role and client
    IP. The ledger names the officers who worked a case, so it is staff material.
    """
    _assert_case_access(case_id, user)
    # A page, not the whole ledger: the response must not grow with the case.
    return [e for e in load_audit_rows() if e["case_id"] == case_id][-limit:]


@router.get("/cases/{case_id}/audit-trail")
def get_audit_trail(
    case_id: str,
    request: Request,
    limit: int = Query(500, ge=1, le=2000),
    user=Depends(require_staff),
):
    """Evidence rows plus the hash-chained audit trail, in chain order.

    Each audit entry carries its own `prev_hash` and `payload_sha256`, so the
    browser can recompute the chain instead of sealing its own copy.
    """
    _assert_case_access(case_id, user)
    entries: list[dict] = []
    evidence: list[dict] = []
    # A case view is not a contiguous slice of the ledger: rows of other cases
    # sit between two rows of this one. So each row gets the predecessor the
    # server computed for it, and the browser checks the row against that.
    # The ledger comes from the table, in chain order, so a row edited in the
    # database fails the check instead of hiding behind a cached copy.
    ledger = load_audit_rows()
    verified, first_bad, legacy_rows = verify_chain(ledger, AUDIT_HMAC_KEY)
    anchors = load_chain_anchors()
    anchors_ok, first_bad_anchor, anchors_checked = verify_anchors(anchors, ledger)
    expected_prev: dict[str, str] = {}
    chain_prev = GENESIS
    for a in ledger:
        expected_prev[a["id"]] = chain_prev
        chain_prev = a["payload_sha256"]
    with SessionLocal() as db:
        for e in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all():
            evidence.append(
                {
                    "id": e.id,
                    "filename": e.filename,
                    "sha256": e.server_sha256,
                    "size_bytes": e.size_bytes,
                    "uploaded_by": e.uploaded_by,
                    "timestamp_utc": e.uploaded_at_utc or e.uploaded_at_ist,
                }
            )
    for a in ledger:
        if a["case_id"] != case_id:
            continue
        entries.append(
            {
                "id": a["id"],
                "case_id": a["case_id"],
                "actor_id": a["user_email"],
                "role": a["role"],
                "client_ip": a["client_ip"],
                "action": a["action"],
                "details": a["details"],
                "timestamp_utc": a["timestamp_utc"],
                "prev_hash": a["prev_hash"],
                "payload_sha256": a["payload_sha256"],
                "expected_prev_hash": expected_prev.get(a["id"], GENESIS),
            }
        )
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "READ_AUDIT_TRAIL",
        f"{len(entries)} entries",
        client_ip=_client_ip(request),
    )
    return {
        "case_id": case_id,
        "entries": entries[-limit:],
        "evidence": evidence,
        "chain": "server",
        # chain_verified is true only when both the keyed links and the
        # independent anchor table verify. A missing anchor makes it false.
        "chain_verified": bool(verified and anchors_ok),
        "chain_links_verified": verified,
        "chain_first_bad_index": first_bad,
        "chain_legacy_rows": legacy_rows,
        "anchors_verified": bool(anchors_ok),
        "anchors_checked": anchors_checked,
        "anchors_total": len(anchors),
        "unanchored_rows": len(ledger) - anchors_checked,
        "chain_first_bad_anchor_sequence": first_bad_anchor,
    }


@router.get("/cases/{case_id}/evidence/{evidence_id}/download")
def download_evidence(
    case_id: str,
    evidence_id: str,
    request: Request,
    user=Depends(get_current_user),
):
    """Serve one stored exhibit only if its bytes still match the captured digest.

    A certificate or a court copy must come from bytes that can be re-checked,
    so a mismatch is a 409 and not a warning. Staff follow the unit scope; a
    citizen is admitted only by the same ownership rule as every other case route.
    """
    _assert_case_access(case_id, user)
    with SessionLocal() as db:
        row = db.get(EvidenceFile, evidence_id)
        # A row of another case is a 404, not a readable object.
        if row is None or row.case_id != case_id:
            raise HTTPException(status_code=404, detail="Evidence not found")
        stored = str(row.storage_path or "")
        recorded = str(row.server_sha256 or "")
        filename = row.filename or "evidence"
        file_type = row.file_type or "application/octet-stream"

    raw = Path(stored).read_bytes() if stored and Path(stored).is_file() else load_evidence_blob(evidence_id)
    if raw is None:
        add_audit(
            case_id,
            user["email"],
            user["role"],
            "EVIDENCE_DOWNLOAD",
            f"evidence={evidence_id} {filename} blob missing",
            client_ip=_client_ip(request),
        )
        raise HTTPException(
            status_code=409,
            detail=(
                "The stored evidence file is missing from the server disk, so it cannot be downloaded or verified. "
                "The SHA-256 digest in the case record is unchanged. On the free hosting tier, the disk resets when "
                "the server restarts or redeploys."
            ),
        )
    actual = hashlib.sha256(raw).hexdigest()
    matched = bool(recorded) and hmac.compare_digest(actual, recorded)
    # Every attempt is on the record, refused or not: a failed check is itself a
    # custody event.
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "EVIDENCE_DOWNLOAD",
        f"evidence={evidence_id} {filename} sha256={actual} matched={'yes' if matched else 'no'}",
        client_ip=_client_ip(request),
    )
    if not matched:
        raise HTTPException(
            status_code=409,
            detail="Evidence hash does not match the digest recorded at capture; refusing to serve the file",
        )
    return Response(
        content=raw,
        media_type=file_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename(filename)}"'},
    )


@router.get("/cases/{case_id}/correlations")
def correlations(case_id: str, user=Depends(get_current_user)):
    case = _assert_case_access(case_id, user)
    # Placeholder ids from citizen intake are not entities: two unrelated
    # complaints both have "VICTIM" and must not show up as correlated cases.
    ids = {n["id"] for n in case["nodes"] if n.get("id") not in PLACEHOLDER_NODE_IDS}
    shared = []
    # P08-F02: shared node ids come from one SQL query, not a full scan of every
    # case document. The scope rule still hides another unit's case.
    for other_id, overlap in shared_node_cases(case_id, ids).items():
        try:
            _assert_case_access(other_id, user)
        except HTTPException:
            continue
        shared.append({"other_case": other_id, "shared_nodes": overlap})
    return {"case_id": case_id, "correlations": shared}


@router.post("/cases/{case_id}/generate-notice")
def generate_notice(case_id: str, request: Request, payload: dict | None = None, user=Depends(require_writer)):
    case = _assert_case_access(case_id, user, write=True)
    target = str((payload or {}).get("target", "VASP"))[:200]
    raw_totals = case.get("totals")
    totals = raw_totals if isinstance(raw_totals, dict) else {}
    traced = (
        " ".join(
            f"Traced {asset}: {entry.get('amount', 0)} ({entry.get('decimals')} decimals)"
            for asset, entry in totals.items()
            if isinstance(entry, dict)
        )
        or "Traced: none recorded"
    )
    content = (
        f"NOTICE u/s 94 BNSS 2023 read with Section 168 BNSS 2023\n"
        f"To: {target}\nCase: {case_id}\n{traced}\nNodes: {len(case['nodes'])}\n\n{DISCLAIMER}\n"
    )
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "GENERATE_NOTICE",
        f"Notice for {target}",
        client_ip=_client_ip(request),
    )
    return {"status": "ok", "notice": content}
