"""Bring-your-own provider key, enforced on the server.

A saved key is encrypted before it reaches Postgres and is never returned. The
list route carries a mask, a fingerprint and timestamps only. Every write adds
an audit row, and the LLM switch stays a separate flag: saving a key never turns
model calls on.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth import ADMIN_ROLES, get_current_user
from ..config import LLM_ENABLED
from ..credentials import PROVIDERS, encrypt_key, fingerprint, mask_key
from ..db import SessionLocal
from ..models import ProviderCredentialRow
from ..net import client_ip as resolve_client_ip
from ..store import add_audit

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])

# A senior officer may manage keys for their unit, but never a citizen or a
# read-only auditor. ADMIN_ROLES covers the lead-investigator and admin roles.
SENIOR_ROLES = {"senior officer", "senior investigating officer", "senior inspector"}


def require_provider_admin(user=Depends(get_current_user)) -> dict:
    """Only an administrator or a senior officer may see or change provider keys."""
    role = (user["role"] or "").strip().lower()
    if role not in ADMIN_ROLES and role not in SENIOR_ROLES:
        raise HTTPException(status_code=403, detail="Administrator or senior officer access required")
    return user


class ProviderView(BaseModel):
    """A provider as the browser may see it: no raw key, ever."""

    provider: str
    configured: bool
    masked_hint: str
    key_fingerprint: str
    enabled: bool
    created_by: str
    created_at: str
    updated_at: str


class ProviderList(BaseModel):
    llm_enabled: bool
    active_provider: str
    providers: list[ProviderView]


class ProviderKeyRequest(BaseModel):
    # No length constraint here on purpose: a Pydantic validation error echoes
    # the rejected input, and that input is the provider key.
    api_key: str = Field(default="")


class ProviderToggleRequest(BaseModel):
    enabled: bool


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _view(row: ProviderCredentialRow) -> ProviderView:
    return ProviderView(
        provider=str(row.provider),
        configured=True,
        masked_hint=str(row.masked_hint),
        key_fingerprint=str(row.key_fingerprint),
        enabled=bool(row.enabled),
        created_by=str(row.created_by),
        created_at=str(row.created_at),
        updated_at=str(row.updated_at),
    )


def _empty(provider: str) -> ProviderView:
    return ProviderView(
        provider=provider,
        configured=False,
        masked_hint="",
        key_fingerprint="",
        enabled=False,
        created_by="",
        created_at="",
        updated_at="",
    )


def _rows(session, owner_email: str) -> dict[str, ProviderCredentialRow]:
    """This owner's provider rows only: one admin must not see another's keys."""
    rows = session.query(ProviderCredentialRow).filter(ProviderCredentialRow.owner_email == owner_email).all()
    return {str(row.provider): row for row in rows}


def _audit(user: dict, action: str, details: str, request: Request) -> None:
    """Write the custody note; the detail carries no key material."""
    add_audit("*", user["email"], user["role"], action, details, client_ip=resolve_client_ip(request))


@router.get("/providers", response_model=ProviderList)
def list_providers(user=Depends(require_provider_admin)) -> ProviderList:
    """Masked state of this owner's providers, plus the current LLM switch."""
    with SessionLocal() as session:
        rows = _rows(session, user["email"])
        views = [_view(rows[p]) if p in rows else _empty(p) for p in PROVIDERS]
        active = next((str(r.provider) for r in rows.values() if bool(r.enabled)), "")
    return ProviderList(llm_enabled=LLM_ENABLED, active_provider=active, providers=views)


@router.put("/providers/{provider}", response_model=ProviderView)
def save_provider_key(provider: str, payload: ProviderKeyRequest, request: Request, user=Depends(require_provider_admin)) -> ProviderView:
    """Save a key, or rotate the existing one. The key is encrypted first.

    A new row starts disabled. Rotation keeps the current enabled flag, because
    replacing a key is not the same act as switching model calls on.
    """
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown provider")
    raw = payload.api_key.strip()
    if not 8 <= len(raw) <= 512:
        raise HTTPException(status_code=400, detail="Provider key must be 8 to 512 characters")
    stamp = _now()
    with SessionLocal() as session:
        row = (
            session.query(ProviderCredentialRow)
            .filter(ProviderCredentialRow.provider == provider, ProviderCredentialRow.owner_email == user["email"])
            .first()
        )
        rotated = row is not None
        if row is None:
            row = ProviderCredentialRow(
                id=str(uuid.uuid4()),
                provider=provider,
                owner_email=user["email"],
                enabled=False,
                created_at=stamp,
            )
            session.add(row)
        try:
            row.encrypted_key = encrypt_key(raw)
        except RuntimeError as exc:
            # An unset cipher key is a configuration fault, not a bad request, and
            # a 500 here would hide the cause from the operator.
            raise HTTPException(status_code=503, detail="CREDENTIAL_ENCRYPTION_KEY not configured") from exc
        row.masked_hint = mask_key(raw)
        row.key_fingerprint = fingerprint(raw)
        row.created_by = user["email"]
        row.updated_at = stamp
        session.commit()
        view = _view(row)
    _audit(
        user,
        "PROVIDER_KEY_ROTATED" if rotated else "PROVIDER_KEY_SAVED",
        f"provider={provider} fingerprint={view.key_fingerprint[:16]} enabled={view.enabled}",
        request,
    )
    return view


@router.delete("/providers/{provider}")
def delete_provider_key(provider: str, request: Request, user=Depends(require_provider_admin)) -> dict:
    """Remove the stored key. Disabling is separate and deletes nothing."""
    with SessionLocal() as session:
        row = (
            session.query(ProviderCredentialRow)
            .filter(ProviderCredentialRow.provider == provider, ProviderCredentialRow.owner_email == user["email"])
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="No stored key for this provider")
        session.delete(row)
        session.commit()
    _audit(user, "PROVIDER_KEY_DELETED", f"provider={provider}", request)
    return {"deleted": True, "provider": provider}


@router.put("/providers/{provider}/enabled", response_model=ProviderView)
def set_provider_enabled(
    provider: str, payload: ProviderToggleRequest, request: Request, user=Depends(require_provider_admin)
) -> ProviderView:
    """Flip the provider switch. One provider is active at a time.

    Enabling needs a stored key. Disabling keeps the row and the key, so calls
    stop without losing the custody record.
    """
    if provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown provider")
    with SessionLocal() as session:
        row = (
            session.query(ProviderCredentialRow)
            .filter(ProviderCredentialRow.provider == provider, ProviderCredentialRow.owner_email == user["email"])
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Save a key before enabling this provider")
        if payload.enabled:
            # Only this owner's other providers are switched off; another
            # account's active provider stays as that owner left it.
            others = (
                session.query(ProviderCredentialRow)
                .filter(
                    ProviderCredentialRow.provider != provider,
                    ProviderCredentialRow.owner_email == user["email"],
                )
                .all()
            )
            for other in others:
                other.enabled = False
        row.enabled = payload.enabled
        row.updated_at = _now()
        session.commit()
        view = _view(row)
    _audit(user, "PROVIDER_ENABLED" if payload.enabled else "PROVIDER_DISABLED", f"provider={provider}", request)
    return view
