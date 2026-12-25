import hashlib
import secrets
from time import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth import create_token, require_admin
from ..db import SessionLocal, demo_login_enabled, get_user, set_demo_login_enabled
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

# Mock accounts that demo sign-in may use. Real seeded accounts such as
# admin@cybernautics.in are deliberately absent, so demo sign-in can never hand
# out a real staff or admin session; those accounts use the real login path.
# Every mock account is marked is_demo on its users row, and app.auth refuses
# demo sessions on every write route.
DEMO_ACCOUNTS: dict[str, dict[str, str]] = {
    "victim.demo@citizen.in": {"role": "Citizen", "name": "Demo Victim", "agency": "Chandigarh"},
    "demo.officer@demo.qnetra.in": {"role": "Demo Officer", "name": "Demo Officer", "agency": "Cyber Cell Chandigarh"},
    "demo.auditor@demo.qnetra.in": {"role": "Auditor", "name": "Demo Auditor", "agency": "FIU-IND Sandbox"},
}

# The public demo sign-in route has its own per-address budget.
_DEMO_HITS: dict[str, list[float]] = {}
_DEMO_WINDOW = 60.0
_DEMO_MAX = 30

# Simple in-process throttle: 5 failed attempts per email+host in 5 minutes.
_FAILS: dict[str, list[float]] = {}
# The login page retries the same attempt on /api/auth/login and then on
# /api/v1/auth/login. A repeat of the same password within this window is that
# retry, so it must not spend a second chance (F-07).
_LAST_FAIL: dict[str, tuple[float, str]] = {}
_WINDOW = 300
_MAX_FAILS = 5
_DEDUPE_SECONDS = 2.0
# Cap both maps so an attacker sending unique emails cannot grow process memory.
MAX_THROTTLE_KEYS = 10000


def _throttle_key(email: str, request: Request) -> str:
    # The key must use the address the proxy chain actually saw; a spoofed
    # X-Forwarded-For would otherwise hand an attacker a fresh bucket per try.
    host = resolve_client_ip(request) or "unknown"
    return f"{email.strip().lower()}|{host}"


def _last_seen(value: Any) -> float:
    """Latest timestamp held for one throttle entry (list of hits or (time, digest))."""
    if isinstance(value, tuple):
        return float(value[0])
    return float(value[-1]) if value else 0.0


def _make_room(mapping: dict[str, Any], now: float, ttl: float) -> bool:
    """Drop only expired entries from a bounded map; say whether a slot is free.

    N-01: evicting the oldest-inserted key let a flood of distinct emails drop a
    live lockout. An entry stays until its own window has passed; if the map is
    still full of live entries the caller fails closed instead.
    """
    if len(mapping) < MAX_THROTTLE_KEYS:
        return True
    for key in [k for k, v in mapping.items() if now - _last_seen(v) >= ttl]:
        mapping.pop(key, None)
    return len(mapping) < MAX_THROTTLE_KEYS


def _check_throttle(key: str):
    """Refuse a locked key and say how long the caller must wait."""
    now = time()
    recent = [t for t in _FAILS.get(key, []) if now - t < _WINDOW]
    # An unknown key is not stored: a failed login must not create an entry
    # before it has actually failed.
    if recent:
        _FAILS[key] = recent
    else:
        _FAILS.pop(key, None)
    if len(recent) >= _MAX_FAILS:
        retry = max(1, int(_WINDOW - (now - recent[0])) + 1)
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed attempts. Try again in {retry} seconds.",
            headers={"Retry-After": str(retry)},
        )


def _record_fail(key: str, password: str):
    """Count one failed login, not one HTTP call.

    The attacker-controlled value never lands in the map: only its digest is
    kept, so a repeat of the same attempt can be recognised without storing a
    password in process memory.
    """
    now = time()
    digest = hashlib.sha256(password.encode()).hexdigest()
    last = _LAST_FAIL.get(key)
    if last and now - last[0] < _DEDUPE_SECONDS and last[1] == digest:
        return
    if key not in _LAST_FAIL:
        _make_room(_LAST_FAIL, now, _DEDUPE_SECONDS)
    if key in _LAST_FAIL or len(_LAST_FAIL) < MAX_THROTTLE_KEYS:
        _LAST_FAIL[key] = (now, digest)
    if key not in _FAILS and not _make_room(_FAILS, now, _WINDOW):
        # Every saved slot is still live, so refuse rather than forget a lockout.
        raise HTTPException(
            status_code=429,
            detail="Too many failed attempts from this server right now. Try again shortly.",
            headers={"Retry-After": str(_WINDOW)},
        )
    _FAILS.setdefault(key, []).append(now)


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class DemoModeRequest(BaseModel):
    enabled: bool


class DemoLoginRequest(BaseModel):
    email: str = Field(max_length=254)


class RegisterRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)
    role: str = "Citizen"
    badge: str = Field(default="", max_length=40)
    agency: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=80)
    mobile: str = Field(default="", max_length=20)


def _demo_ready(host: str) -> bool:
    """Bounded per-address limit for the public demo sign-in route."""
    now = time()
    recent = [t for t in _DEMO_HITS.get(host, []) if now - t < _DEMO_WINDOW]
    if recent:
        _DEMO_HITS[host] = recent
    else:
        _DEMO_HITS.pop(host, None)
    if len(recent) >= _DEMO_MAX:
        return False
    if host not in _DEMO_HITS and not _make_room(_DEMO_HITS, now, _DEMO_WINDOW):
        return False
    _DEMO_HITS.setdefault(host, []).append(now)
    return True


def _ensure_demo_user(email: str) -> dict[str, str]:
    """Create or repair one mock demo account with a random password.

    The random password means the real login path cannot sign in a mock demo
    account. The seeded victim.demo row keeps its existing password so the
    development seed and its tests still work. Every branch sets is_demo so the
    write guard and the read isolation can trust the row.
    """
    spec = DEMO_ACCOUNTS[email]
    with SessionLocal() as session:
        row = session.get(UserRow, email)
        if row is None:
            row = UserRow(
                email=email,
                password=hash_password(secrets.token_urlsafe(32)),
                role=spec["role"],
                name=spec["name"],
                badge="DEMO",
                agency=spec["agency"],
                email_verified=True,
                is_demo=True,
            )
            session.add(row)
        else:
            row.role = spec["role"]
            row.name = spec["name"]
            row.badge = "DEMO"
            row.agency = spec["agency"]
            row.email_verified = True
            row.is_demo = True
            if email != "victim.demo@citizen.in":
                row.password = hash_password(secrets.token_urlsafe(32))
        session.commit()
    return spec


@router.get("/demo-mode")
def get_demo_mode() -> dict[str, bool]:
    """Public: report whether the runtime demo mode switch is on."""
    return {"enabled": demo_login_enabled()}


@router.put("/demo-mode")
def put_demo_mode(req: DemoModeRequest, request: Request, user=Depends(require_admin)) -> dict[str, bool]:
    """Admin: flip the runtime demo switch without a Render env change or redeploy."""
    enabled = set_demo_login_enabled(req.enabled, user["email"])
    from ..store import add_audit

    add_audit("*", user["email"], user["role"], "DEMO_MODE_CHANGED", f"enabled={enabled}", client_ip=resolve_client_ip(request))
    return {"enabled": enabled}


@router.post("/demo-login")
def demo_login(req: DemoLoginRequest, request: Request) -> dict[str, str]:
    """Sign in a mock demo account only, and only while demo mode is on."""
    if not demo_login_enabled():
        raise HTTPException(status_code=403, detail="Demo sign-in is disabled.")
    host = resolve_client_ip(request) or "unknown"
    if not _demo_ready(host):
        raise HTTPException(status_code=429, detail="Too many demo sign-in attempts. Try again shortly.")
    email = req.email.strip().lower()
    if email not in DEMO_ACCOUNTS:
        raise HTTPException(status_code=403, detail="Demo sign-in accepts demo accounts only.")
    spec = _ensure_demo_user(email)
    token = create_token(email, spec["role"])
    return {"access_token": token, "token_type": "bearer", "role": spec["role"], "email": email, "name": spec["name"]}


@router.post("/register")
def register(req: RegisterRequest):
    # Server-assigned role: self-requested officer/admin is always overridden.
    if len(req.password or "") < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    email = req.email.strip().lower()
    # An empty or malformed address made an account that could never sign in
    # again, because login rejects an empty email before the lookup.
    if not email or "@" not in email or any(ch.isspace() for ch in email) or email.startswith("@") or email.endswith("@"):
        raise HTTPException(status_code=400, detail="A valid email address is required")
    role = PUBLIC_REGISTRATION_ROLE
    hp = hash_password(req.password)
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
    response: dict[str, object] = {"access_token": token, "token_type": "bearer", "role": role, "email": email, "name": req.name}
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
        _record_fail(key, req.password)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    _FAILS.pop(key, None)
    _LAST_FAIL.pop(key, None)
    token = create_token(email, user["role"])
    # The login page keeps the display name in the tab session and the citizen
    # helpdesk uses it to prefill the complaint, so the login answer carries it.
    return {"access_token": token, "token_type": "bearer", "role": user["role"], "email": email, "name": user.get("name", "")}
