from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..config import APP_ENV
from ..db import engine, ping

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    db_ok, db_error = ping()
    body = {
        "status": "ok" if db_ok else "degraded",
        "env": APP_ENV,
        "database": {
            "engine": engine.dialect.name,
            "connected": db_ok,
            **(({"error": db_error} if db_error else {})),
        },
        # No host names, ports or credentials on a public health check.
        "graph": {"enabled": False, "status": "optional"},
        "rpc_adapter": "fallback_simulator",
    }
    return body if db_ok else JSONResponse(status_code=503, content=body)
