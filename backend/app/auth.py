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
