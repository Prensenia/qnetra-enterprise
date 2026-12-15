"""Verify the server audit chain and its independent anchors.

This route returns counts, flags and the first failing row index/sequence only;
it never returns the ledger contents. A failure is a finding, never repaired
here.
"""

from fastapi import APIRouter, Depends, Request

from ..audit import verify_anchors, verify_chain
from ..auth import require_staff
from ..config import AUDIT_HMAC_KEY
from ..db import load_audit_rows, load_chain_anchors
from ..net import client_ip as resolve_client_ip
from ..store import add_audit, utc_now

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("/verify")
def verify_audit_chain(request: Request, user=Depends(require_staff)):
    """Recompute the keyed chain and check the anchor table against it."""
    ledger = load_audit_rows()
    verified, first_bad, legacy_rows = verify_chain(ledger, AUDIT_HMAC_KEY)
    anchors = load_chain_anchors()
    anchors_ok, first_bad_anchor, anchors_checked = verify_anchors(anchors, ledger)
    result = {
        "verified": bool(verified and anchors_ok),
        "chain_verified": bool(verified),
        "rows": len(ledger),
        "keyed_rows": len(ledger) - legacy_rows,
        "legacy_rows": legacy_rows,
        "first_bad_index": first_bad,
        "anchors_verified": bool(anchors_ok),
        "anchors_checked": anchors_checked,
        "anchors_total": len(anchors),
        "unanchored_rows": len(ledger) - anchors_checked,
        "first_bad_anchor_sequence": first_bad_anchor,
        "key_configured": bool(AUDIT_HMAC_KEY),
        "checked_at_utc": utc_now(),
    }
    add_audit(
        "*",
        user["email"],
        user["role"],
        "VERIFY_CHAIN",
        f"verified={result['verified']} rows={result['rows']} first_bad={first_bad} anchors_ok={anchors_ok}",
        client_ip=resolve_client_ip(request),
    )
    return result
