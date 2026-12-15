"""Admin-only BYOK management for blockchain data provider keys.

The key is encrypted before it reaches Postgres and is never returned. The list
carries only a mask, a fingerprint and timestamps. Every write appends an audit
row that contains no key material.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..chain_credentials import CHAIN_PROVIDERS, env_key
from ..credentials import encrypt_key, fingerprint, mask_key
from ..db import SessionLocal
from ..models import ChainKeyRow
from ..net import client_ip as resolve_client_ip
from ..store import add_audit
from .byok import require_provider_admin

router = APIRouter(prefix="/api/v1/settings/chain-keys", tags=["chain-keys"])


class ChainKeyView(BaseModel):
    """A chain provider as the browser may see it: never the raw key."""

    provider: str
    configured: bool
    source: str
    masked_hint: str
    key_fingerprint: str
    created_by: str
    created_at: str
    updated_at: str


class ChainKeyList(BaseModel):
    providers: list[ChainKeyView]


class ChainKeyRequest(BaseModel):
    # No length constraint here: a Pydantic error echoes the rejected input, and
    # that input is the provider key.
    api_key: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _view(provider: str, row: ChainKeyRow | None) -> ChainKeyView:
    if row is not None:
        return ChainKeyView(
            provider=provider,
            configured=True,
            source="stored",
            masked_hint=str(row.masked_hint),
            key_fingerprint=str(row.key_fingerprint),
            created_by=str(row.created_by),
            created_at=str(row.created_at),
            updated_at=str(row.updated_at),
        )
    env_value = env_key(provider)
    if env_value:
        return ChainKeyView(
            provider=provider,
            configured=True,
            source="env",
            masked_hint=mask_key(env_value),
            key_fingerprint="",
            created_by="environment",
            created_at="",
            updated_at="",
        )
    return ChainKeyView(
        provider=provider,
        configured=False,
        source="none",
        masked_hint="",
        key_fingerprint="",
        created_by="",
        created_at="",
        updated_at="",
    )


def _rows(session) -> dict[str, ChainKeyRow]:
    return {str(row.provider): row for row in session.query(ChainKeyRow).all()}


def _audit(user: dict, action: str, details: str, request: Request) -> None:
    add_audit("*", user["email"], user["role"], action, details, client_ip=resolve_client_ip(request))


@router.get("", response_model=ChainKeyList)
def list_chain_keys(user=Depends(require_provider_admin)) -> ChainKeyList:
    """Masked state of every chain provider."""
    with SessionLocal() as session:
        rows = _rows(session)
        views = [_view(provider, rows.get(provider)) for provider in CHAIN_PROVIDERS]
    return ChainKeyList(providers=views)


@router.put("/{provider}", response_model=ChainKeyView)
def save_chain_key(provider: str, payload: ChainKeyRequest, request: Request, user=Depends(require_provider_admin)) -> ChainKeyView:
    """Save or rotate one chain key. The key is encrypted before storage."""
    if provider not in CHAIN_PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown chain provider")
    raw = payload.api_key.strip()
    if not 8 <= len(raw) <= 512:
        raise HTTPException(status_code=400, detail="Provider key must be 8 to 512 characters")
    stamp = _now()
    with SessionLocal() as session:
        row = session.query(ChainKeyRow).filter(ChainKeyRow.provider == provider).first()
        rotated = row is not None
        if row is None:
            row = ChainKeyRow(
                id=str(uuid.uuid4()),
                provider=provider,
                created_by=user["email"],
                created_at=stamp,
            )
            session.add(row)
        try:
            row.encrypted_key = encrypt_key(raw)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="CREDENTIAL_ENCRYPTION_KEY not configured") from exc
        row.masked_hint = mask_key(raw)
        row.key_fingerprint = fingerprint(raw)
        row.updated_at = stamp
        session.commit()
        view = _view(provider, row)
    _audit(
        user,
        "CHAIN_KEY_ROTATED" if rotated else "CHAIN_KEY_SAVED",
        f"provider={provider} fingerprint={view.key_fingerprint[:16]}",
        request,
    )
    return view


@router.delete("/{provider}")
def delete_chain_key(provider: str, request: Request, user=Depends(require_provider_admin)) -> dict:
    """Remove a stored chain key. An environment key, if any, still applies."""
    if provider not in CHAIN_PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown chain provider")
    with SessionLocal() as session:
        row = session.query(ChainKeyRow).filter(ChainKeyRow.provider == provider).first()
        if row is None:
            raise HTTPException(status_code=404, detail="No stored key for this provider")
        session.delete(row)
        session.commit()
    _audit(user, "CHAIN_KEY_DELETED", f"provider={provider}", request)
    return {"deleted": True, "provider": provider}
