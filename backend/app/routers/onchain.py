from fastapi import APIRouter, Depends

from ..auth import require_staff
from ..config import ETHERSCAN_API_KEY
from ..onchain import UNSCORED, live_feed_configured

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
