import os
import sys
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import CORS_ORIGINS
from .routers import (
    auth,
    ingest,
    onchain,
    analyze,
    correlate,
    dashboard,
    cases,
    settings,
    byok,
    audit_verify,
    chain_keys,
    health,
    vasp,
    citizen,
    officer,
    forensics,
    reporting,
    cashout,
)
from .store import bootstrap


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Migrations and seeding belong to the app start, not to the import of a
    # module: a linter or a test collector must not migrate the database.
    bootstrap()
    # Neo4j is optional and is not part of the deployed pilot (graph reads fall
    # back to the case data). The driver retries an absent server with backoff,
    # which used to stall boot by tens of seconds and could trip the platform
    # health check, so seeding is opt-in.
    if os.getenv("QNETRA_SEED_NEO4J", "").strip().lower() in {"1", "true", "yes"}:
        try:
            # seed_neo4j.py lives in backend/, one level above app/.
            sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
            import seed_neo4j

            seed_neo4j.main()
        except Exception as e:
            print("Neo4j seed skipped:", e)
    yield


app = FastAPI(title="Q-Netra Enterprise Suite", version="1.0.0", lifespan=lifespan)

# Only known front-end origins. A wildcard with credentials lets any website call
# a police API; tokens travel in the Authorization header, so credentials are off.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Demo-Mode"],
)

# The frontend historically called /api/auth/* while the canonical prefix is
# /api/v1/auth; serve both so neither client build hits a 404 for login.
_legacy_auth = APIRouter(prefix="/api/auth", tags=["auth-legacy"])
_legacy_auth.add_api_route("/login", auth.login, methods=["POST"])
_legacy_auth.add_api_route("/register", auth.register, methods=["POST"])
app.include_router(_legacy_auth)

app.include_router(auth.router)
app.include_router(ingest.router)
app.include_router(onchain.router)
app.include_router(analyze.router)
app.include_router(dashboard.router)
app.include_router(cases.router)
app.include_router(settings.router)
app.include_router(byok.router)
app.include_router(audit_verify.router)
app.include_router(chain_keys.router)
app.include_router(health.router)
app.include_router(vasp.router)
app.include_router(citizen.router)
app.include_router(officer.router)
app.include_router(forensics.router)
app.include_router(reporting.router)
app.include_router(cashout.router)
app.include_router(correlate.router)


@app.get("/")
def root():
    return {"service": "Q-Netra Enterprise", "status": "ok"}
