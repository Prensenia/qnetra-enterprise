from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..auth import require_staff
from ..chain_adapters import fetch_address_transfers
from ..config import ETHERSCAN_API_KEY
from ..net import client_ip as resolve_client_ip
from ..onchain import UNSCORED, live_feed_configured
from ..store import add_audit

router = APIRouter(prefix="/api/v1/onchain", tags=["onchain"])


@router.get("/enrich/{address}")
def enrich(address: str, user=Depends(require_staff)):
    """On-chain telemetry for one address.

    This endpoint used to be public and returned fixed numbers as if a chain had
    answered. With no RPC key it now says the source is unavailable instead of
    inventing a balance, and it requires a staff token.
    """
    if not live_feed_configured():
        return {
            "address": address,
            "source": "unavailable",
            "balance_usdt": None,
            "tx_count": None,
            "risk_flags": [],
            "score": UNSCORED,
            "score_basis": "no live on-chain feed or GraphSense endpoint is configured",
            "offline": True,
            "detail": "No on-chain RPC or explorer key is configured",
        }
    return {
        "address": address,
        "source": "etherscan" if ETHERSCAN_API_KEY else "graphsense",
        "balance_usdt": None,
        "tx_count": None,
        "risk_flags": [],
        # A configured endpoint is not a measurement: nothing has been fetched.
        "score": None,
        "score_basis": "a feed is configured but no address record has been fetched, so no score is asserted",
        "offline": False,
        "detail": "Explorer configured; fetch the address record before relying on it",
    }


@router.get("/address/{address}/transfers")
def address_transfers(
    address: str,
    request: Request,
    chain: str = Query(default="ethereum", max_length=32),
    limit: int = Query(default=25, ge=1, le=100),
    user=Depends(require_staff),
):
    """Normalized transfers for one address from the configured provider.

    No key means the feature is off: the answer is 200 with ``available: false``
    and a clear message, never invented transfers.
    """
    result = fetch_address_transfers(address, chain=chain, limit=limit)
    if result.get("error") in {"unsupported_chain", "invalid_address"}:
        raise HTTPException(status_code=400, detail=str(result.get("detail") or "Invalid request"))
    add_audit(
        "*",
        user["email"],
        user["role"],
        "ONCHAIN_FETCH",
        f"provider={result.get('provider', '')} chain={result.get('chain', '')} available={result.get('available', False)} transfers={len(result.get('transfers', []))}",
        client_ip=resolve_client_ip(request),
    )
    return result
