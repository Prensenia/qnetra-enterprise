from time import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth import create_token
from ..db import SessionLocal, get_user
from ..models import UserRow
from ..net import client_ip as resolve_client_ip
from ..security import hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

PUBLIC_REGISTRATION_ROLE = "Citizen"
ELEVATED_ROLES = {
    "officer",
    "admin",
    "administrator",
    "superadmin",
    "super admin",
    "lead investigator",
    "investigator",
    "auditor",
    "compliance auditor",
    "supervisor",
    "analyst",
}

# Simple in-process throttle: 5 failed attempts per email+host in 5 minutes.
_FAILS: dict[str, list[float]] = {}
_WINDOW = 300
_MAX_FAILS = 5


def _throttle_key(email: str, request: Request) -> str:
    # The key must use the address the proxy chain actually saw; a spoofed
    # X-Forwarded-For would otherwise hand an attacker a fresh bucket per try.
    host = resolve_client_ip(request) or "unknown"
    return f"{email.strip().lower()}|{host}"


def _check_throttle(key: str):
    now = time()
    recent = [t for t in _FAILS.get(key, []) if now - t < _WINDOW]
    _FAILS[key] = recent
    if len(recent) >= _MAX_FAILS:
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 5 minutes.")


def _record_fail(key: str):
    _FAILS.setdefault(key, []).append(time())


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class RegisterRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)
    role: str = "Citizen"
    badge: str = Field(default="", max_length=40)
    agency: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=80)
    mobile: str = Field(default="", max_length=20)


@router.post("/register")
def register(req: RegisterRequest):
    # Server-assigned role: self-requested officer/admin is always overridden.
    if len(req.password or "") < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    role = PUBLIC_REGISTRATION_ROLE
    hp = hash_password(req.password)
    email = req.email.strip().lower()
    with SessionLocal() as session:
        if session.get(UserRow, email):
            raise HTTPException(status_code=400, detail="Email already registered")
        session.add(
            UserRow(
                email=email,
                password=hp,
                role=role,
                name=req.name,
                badge=req.badge,
                agency=req.agency or req.city,
            )
        )
        session.commit()
    token = create_token(email, role)
    response: dict[str, object] = {"access_token": token, "token_type": "bearer", "role": role, "email": email}
    if (req.role or "").strip().lower() in ELEVATED_ROLES:
        response["role_downgraded"] = True
        response["requested_role"] = req.role
    return response


@router.post("/login")
def login(req: LoginRequest, request: Request):
    email = req.email.strip().lower()
    key = _throttle_key(email, request)
    _check_throttle(key)
    user = get_user(email)
    if not user or not verify_password(user["password"], req.password):
        _record_fail(key)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    _FAILS.pop(key, None)
    token = create_token(email, user["role"])
    return {"access_token": token, "token_type": "bearer", "role": user["role"], "email": email}
