"""P2P / fiat-to-crypto correlation route.

The route is a thin wrapper around the deterministic engine: it validates the
shape, enforces staff access and case scope, writes an audit row with counts (no
raw account or address data in the audit details) and returns the hypothesis
result with its limits.
"""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from ..access import assert_case_access
from ..auth import require_staff
from ..correlate import correlate
from ..net import client_ip as resolve_client_ip
from ..store import add_audit

router = APIRouter(prefix="/api/v1/correlate", tags=["correlate"])


class BankRowIn(BaseModel):
    timestamp: str = Field(max_length=64)
    amount: float = Field(gt=0, le=1_000_000_000_000)
    utr: str = Field(default="", max_length=80)
    counterparty: str = Field(default="", max_length=200)
    direction: str = Field(default="debit", max_length=16)
    bank: str = Field(default="", max_length=80)


class ChainTransferIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    tx_hash: str = Field(min_length=1, max_length=200)
    timestamp: str = Field(max_length=64)
    from_address: str = Field(alias="from", min_length=1, max_length=200)
    to_address: str = Field(alias="to", min_length=1, max_length=200)
    amount: float = Field(gt=0, le=1_000_000_000_000_000)
    token: str = Field(default="USDT", max_length=20)
    chain: str = Field(default="unknown", max_length=32)
    exchange: str = Field(default="", max_length=80)
    deposit_tag: str = Field(default="", max_length=80)


class CorrelateP2PRequest(BaseModel):
    case_id: str | None = Field(default=None, max_length=64)
    bank_rows: list[BankRowIn] = Field(min_length=1, max_length=500)
    chain_transfers: list[ChainTransferIn] = Field(min_length=1, max_length=2000)
    usdt_inr_rate: float | None = Field(default=None, gt=0, le=1_000_000_000)
    rate_source: str = Field(default="", max_length=120)
    rate_date: str = Field(default="", max_length=32)
    max_window_seconds: int = Field(default=24 * 60 * 60, ge=60, le=7 * 24 * 60 * 60)


@router.post("/p2p")
def correlate_p2p(payload: CorrelateP2PRequest, request: Request, user=Depends(require_staff)):
    """Score candidate bank-debit to chain-transfer pairs as hypotheses only."""
    if payload.case_id:
        assert_case_access(payload.case_id, user)
    result = correlate(
        [row.model_dump() for row in payload.bank_rows],
        [row.model_dump(by_alias=True) for row in payload.chain_transfers],
        usdt_inr_rate=payload.usdt_inr_rate,
        rate_source=payload.rate_source,
        rate_date=payload.rate_date,
        max_window_seconds=payload.max_window_seconds,
    )
    add_audit(
        payload.case_id or "*",
        user["email"],
        user["role"],
        "CORRELATE_P2P",
        f"engine={result['engine_version']} bank_rows={len(payload.bank_rows)} chain_transfers={len(payload.chain_transfers)} candidates={result['candidate_count']}",
        client_ip=resolve_client_ip(request),
    )
    return {"case_id": payload.case_id, "source": "deterministic_engine", **result}
