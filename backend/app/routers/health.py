"""Deep health check: the checks a deploy and an on-call officer both need."""

import logging
import tempfile
from pathlib import Path

from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from ..auth import require_staff
from ..chain_credentials import resolve_chain_key
from ..config import APP_ENV, LLM_ENABLED, USE_NEO4J
from ..db import EVIDENCE_DIR, alembic_config, engine, ping
from .forensics import neo4j_available

router = APIRouter(tags=["health"])
log = logging.getLogger("qnetra.health")


def _database_check() -> dict:
    """A real query, not a socket probe: SELECT 1 proves the session works."""
    ok, error = ping()
    if error:
        log.warning("database ping failed: %s", error)
    return {"status": "ok" if ok else "fail", "engine": engine.dialect.name, "connected": ok}


def _evidence_check() -> dict:
    """Write and remove a probe file: read-only storage fails the Section 63 export."""
    try:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=EVIDENCE_DIR, prefix=".health-", delete=False) as probe:
            probe.write(b"ok")
            name = Path(probe.name)
        name.unlink(missing_ok=True)
        return {"status": "ok", "writable": True}
    except OSError as exc:
        log.warning("evidence volume check failed: %s", exc)
        return {"status": "fail", "writable": False}


def _migration_check() -> dict:
    """Compare the recorded revision with the head in this image."""
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    try:
        with engine.connect() as conn:
            current = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    except Exception as exc:  # table missing on a fresh database
        log.warning("migration head read failed: %s", exc)
        return {"status": "fail", "expected": head, "current": None}
    return {"status": "ok" if current == head else "fail", "expected": head, "current": current}


def _llm_check() -> dict:
    """Report the switch and the enabled provider name only, never a key."""
    provider = ""
    if LLM_ENABLED:
        from ..db import SessionLocal
        from ..models import ProviderCredentialRow

        try:
            with SessionLocal() as session:
                row = session.query(ProviderCredentialRow).filter(ProviderCredentialRow.enabled.is_(True)).first()
                provider = str(row.provider) if row else ""
        except Exception as exc:
            log.warning("llm state read failed: %s", exc)
    return {"status": "ok", "enabled": LLM_ENABLED, "provider": provider}


def _graph_check() -> dict:
    """Report the optional Neo4j path truthfully: off, on, or on but unreachable.

    The old hardcoded false told the UI the graph was off even when
    QNETRA_USE_NEO4J was set, so the Neo4j pill could never go green.
    """
    if not USE_NEO4J:
        return {"enabled": False, "status": "optional"}
    return {"enabled": True, "status": "ok" if neo4j_available() else "unreachable"}


# Keyless public fallback per provider; bitquery has none.
_PUBLIC_FALLBACK = {"etherscan": "ethplorer", "tronscan": "trongrid/tronscan", "bitquery": ""}


def _rpc_check() -> dict:
    """The adapter that would serve each chain with today's keys, not a constant.

    The route used to answer "fallback_simulator" while the adapters make real
    HTTP calls; a deploy check must report what is actually configured. No key
    value is ever reported, only which adapter and source would be used.
    """
    state: dict = {}
    for provider, fallback in _PUBLIC_FALLBACK.items():
        try:
            key, source = resolve_chain_key(provider)
        except Exception as exc:  # a missing or rotated credential key must not fail /health
            log.warning("chain key read failed for %s: %s", provider, exc)
            # A stored key that cannot be decrypted raises on the real fetch
            # route before any public fallback runs, so the breakage is what
            # health must report — not a pretended keyless path.
            state[provider] = {"adapter": provider, "mode": "error"}
            continue
        if key:
            state[provider] = {"adapter": provider, "mode": source}
        else:
            state[provider] = {"adapter": fallback, "mode": "public" if fallback else "no_key"}
    return state


def _rpc_adapter_summary(state: dict) -> str:
    """One flat string for the dashboard pill: every usable source with its mode.

    An unreadable stored key (mode "error") is a broken source, so it is left
    out; with every source broken the pill reads "none" and stays off.
    """
    usable = {"public", "env", "stored"}
    parts = [f"{info['adapter']}({info['mode']})" for info in state.values() if info["mode"] in usable]
    return "+".join(parts) or "none"


def _checks() -> dict:
    """Run every dependency check once for both the public and staff routes."""
    return {
        "database": _database_check(),
        "evidence": _evidence_check(),
        "migrations": _migration_check(),
        "llm": _llm_check(),
        "graph": _graph_check(),
        "rpc": _rpc_check(),
    }


@router.get("/health")
def health():
    """Short public status only: no env, revisions, provider or error detail."""
    checks = _checks()
    # Graph is optional: an unreachable Neo4j must not fail the public health
    # check because every graph read falls back to the stored case data.
    required = ("database", "evidence", "migrations", "llm")
    ok = all(checks[name]["status"] == "ok" for name in required)
    body = {
        "status": "ok" if ok else "degraded",
        # Kept for the dashboard and the Fly probe that read the old flat fields.
        "database_connected": checks["database"]["connected"],
        "graph": checks["graph"],
        # The real adapter state; the old answer hardcoded "fallback_simulator".
        "rpc_adapter": _rpc_adapter_summary(checks["rpc"]),
    }
    return body if ok else JSONResponse(status_code=503, content=body)


@router.get("/health/details")
def health_details(user=Depends(require_staff)):
    """Full diagnostics for staff: env, migration revisions and provider name."""
    checks = _checks()
    required = ("database", "evidence", "migrations", "llm")
    ok = all(checks[name]["status"] == "ok" for name in required)
    return {
        "status": "ok" if ok else "degraded",
        "env": APP_ENV,
        "checks": checks,
        "database_connected": checks["database"]["connected"],
        "graph": checks["graph"],
        "rpc_adapter": _rpc_adapter_summary(checks["rpc"]),
        "rpc": checks["rpc"],
    }
