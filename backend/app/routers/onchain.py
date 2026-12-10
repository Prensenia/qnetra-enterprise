from fastapi import APIRouter, Depends

from ..auth import require_staff
from ..config import ETHERSCAN_API_KEY

router = APIRouter(prefix="/api/v1/onchain", tags=["onchain"])


@router.get("/enrich/{address}")
def enrich(address: str, user=Depends(require_staff)):
    """On-chain telemetry for one address.

    This endpoint used to be public and returned fixed numbers as if a chain had
    answered. With no RPC key it now says the source is unavailable instead of
    inventing a balance, and it requires a staff token.
    """
    if not ETHERSCAN_API_KEY:
        return {
            "address": address,
            "source": "unavailable",
            "balance_usdt": None,
            "tx_count": None,
            "risk_flags": [],
            "offline": True,
            "detail": "No on-chain RPC or explorer key is configured",
        }
    return {
        "address": address,
        "source": "etherscan",
        "balance_usdt": None,
        "tx_count": None,
        "risk_flags": [],
        "offline": False,
        "detail": "Explorer configured; fetch the address record before relying on it",
    }
