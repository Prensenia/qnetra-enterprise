import hashlib
from datetime import datetime, timedelta

import jwt
from fastapi import Depends, Header, HTTPException
from jwt import InvalidTokenError

from .config import JWT_ALGORITHM, JWT_EXPIRE_MINUTES, JWT_SECRET_KEY
from typing import cast

from .db import get_user

# A self-registered account can only ever be a Citizen. Everything below treats
# anything that is not a citizen as staff, and a short list of read-only roles as
# unable to write.
READ_ONLY_ROLES = {"auditor", "compliance auditor", "citizen"}
ADMIN_ROLES = {"lead investigator", "admin", "administrator", "agency admin", "super admin"}

# The mock demo accounts. Exactly these three addresses are demo (the users row
# also carries is_demo); a looser pattern such as ".demo." would swallow real
# registrations like rahul.demo.sharma@gmail.com and lock their owners out.
DEMO_EMAILS = frozenset({"victim.demo@citizen.in", "demo.officer@demo.qnetra.in", "demo.auditor@demo.qnetra.in"})


def is_demo_account(user: dict) -> bool:
    """True for a mock demo session, by row mark or exact mock address.

    The exact-address check catches an account whose row predates the is_demo
    backfill (the live database has not run migration 0018 yet) without
    capturing a real person whose address merely contains "demo".
    """
    return bool(user.get("is_demo")) or str(user.get("email") or "").strip().lower() in DEMO_EMAILS


def refuse_demo(user: dict) -> dict:
    """Shared write guard: a demo session never changes a real or demo record.

    Every write path that cannot sit behind require_writer (the citizen filing
    and upload routes, which admit citizens by design) calls this one guard
    instead of re-implementing the check per route.
    """
    if is_demo_account(user):
        raise HTTPException(status_code=403, detail="Demo accounts cannot write")
    return user


def create_token(email, role):
    expire = datetime.utcnow() + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {"sub": email, "role": role, "exp": expire}
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_token(token):
    # PyJWT replaced python-jose 3.5.0, which carries an unpatched critical
    # advisory (CVE-2026-85394). Only HS256 is accepted, as before.
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization.split(" ", 1)[1]
    payload = decode_token(token)
    email = payload.get("sub")
    # Read the account on every request so a downgrade or a deletion takes effect
    # on the next call instead of living on in a process cache.
    user = get_user(email)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    # agency travels with the caller: case scope is decided per unit, so the
    # claim has to arrive with the request and not be looked up again.
    return {
        "email": user["email"],
        "role": user["role"],
        "agency": user.get("agency", ""),
        "name": user.get("name", ""),
        "badge": user.get("badge", ""),
        "email_verified": user.get("email_verified", False),
        # The demo mark travels with the caller: reads and writes scope on it.
        "is_demo": user.get("is_demo", False),
    }


def is_read_only(role: str) -> bool:
    return (role or "").strip().lower() in READ_ONLY_ROLES


def require_staff(user=Depends(get_current_user)):
    if (user["role"] or "").strip().lower() == "citizen":
        raise HTTPException(status_code=403, detail="Staff access required")
    return user


def require_writer(user=Depends(require_staff)):
    if is_read_only(user["role"]):
        raise HTTPException(status_code=403, detail="Read-only role cannot write")
    # Every officer write funnels through this one dependency, so a mock demo
    # session is refused on all of them without a per-route copy of the check.
    if is_demo_account(user):
        raise HTTPException(status_code=403, detail="Demo accounts cannot write")
    return user


def require_admin(user=Depends(get_current_user)):
    if (user["role"] or "").strip().lower() not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


def _check_api_key(raw_key: str):
    from .db import SessionLocal
    from .models import ApiKeyRow

    if not raw_key:
        raise HTTPException(status_code=401, detail="Missing API key")
    digest = hashlib.sha256(raw_key.encode()).hexdigest()
    with SessionLocal() as session:
        row = session.query(ApiKeyRow).filter(ApiKeyRow.key_sha256 == digest).first()
        if row is None or cast(bool, row.revoked):
            raise HTTPException(status_code=401, detail="Invalid API key")
        # The key is scoped to the unit that issued it; it is not a master key.
        return {"email": f"api-key:{row.name}", "role": "Service", "agency": str(row.agency or "")}


def machine_or_staff(
    x_api_key: str = Header(None),
    authorization: str = Header(None),
):
    """Ingest endpoints accept an officer token or a machine API key."""
    if x_api_key:
        return _check_api_key(x_api_key)
    if not authorization:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return require_writer(get_current_user(authorization))
