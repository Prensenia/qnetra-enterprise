from fastapi import APIRouter
from fastapi.responses import JSONResponse
import logging

from ..config import APP_ENV
from ..db import engine, ping

router = APIRouter(tags=["health"])
log = logging.getLogger("qnetra.health")


@router.get("/health")
def health():
    db_ok, db_error = ping()
    if db_error:
        # The driver message can name the host, the port and the role, so it goes
        # to the log and not into a public response.
        log.warning("database ping failed: %s", db_error)
    body = {
        "status": "ok" if db_ok else "degraded",
        "env": APP_ENV,
        "database": {"engine": engine.dialect.name, "connected": db_ok},
        # No host names, ports or credentials on a public health check.
        "graph": {"enabled": False, "status": "optional"},
        "rpc_adapter": "fallback_simulator",
    }
    return body if db_ok else JSONResponse(status_code=503, content=body)
