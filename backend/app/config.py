import os
import secrets
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development")
IS_PRODUCTION = APP_ENV.strip().lower() in {"production", "prod"}
TZ = os.getenv("TZ", "Asia/Kolkata")
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
PORT = int(os.getenv("PORT", "8000"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))
# A real chain source. Until one is configured the tracer reports UNSCORED and
# must not fill the gap with a number (D16).
GRAPHSENSE_URL = os.getenv("GRAPHSENSE_URL", "").strip()

# A fiat conversion needs a rate, its source and its date. Without all three the
# amount is reported as unknown instead of divided by a guessed rate.
USDT_INR_RATE = os.getenv("USDT_INR_RATE", "").strip()
USDT_INR_RATE_SOURCE = os.getenv("USDT_INR_RATE_SOURCE", "").strip()
USDT_INR_RATE_DATE = os.getenv("USDT_INR_RATE_DATE", "").strip()


def usdt_inr_rate() -> float | None:
    """Return the configured rate only when its source and date are present."""
    if not (USDT_INR_RATE and USDT_INR_RATE_SOURCE and USDT_INR_RATE_DATE):
        return None
    try:
        rate = float(USDT_INR_RATE)
    except ValueError:
        return None
    return rate if rate > 0 else None


# Neo4j is optional. When it is off (the deployed pilot) no request may wait on a
# driver connection attempt.
USE_NEO4J = os.getenv("QNETRA_USE_NEO4J", "").strip().lower() in {"1", "true", "yes"}
# The operator must state where the data is stored. There is no default: the
# Section 63 certificate prints this value, and a silent "India" would be a
# false attestation when the database lives elsewhere (today it is Neon,
# Singapore). Unset, the certificate makes no hosting-region claim at all.
HOSTING_LOCATION = os.getenv("HOSTING_LOCATION", "").strip()
# Every complaint is filed to a desk at intake. An unowned complaint would be
# readable by every unit, so the pilot's intake desk is the default owner.
DEFAULT_INTAKE_UNIT = os.getenv("DEFAULT_INTAKE_UNIT", "Cyber Cell Chandigarh").strip()
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,https://qnetra-enterprise.vercel.app",
    ).split(",")
    if origin.strip()
]

# There is no fallback signing key. A committed default is a published
# credential: anyone who reads the repo could mint an officer token. Production
# refuses to boot without JWT_SECRET_KEY; development gets a random per-process
# secret and is told, once, that sessions end at restart.
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
if not JWT_SECRET_KEY:
    if IS_PRODUCTION:
        raise RuntimeError("Q-Netra production configuration invalid: JWT_SECRET_KEY must be set to a unique secret")
    JWT_SECRET_KEY = secrets.token_urlsafe(48)
    print("[config] JWT_SECRET_KEY is not set: generated a temporary secret for this process. Sessions will not survive a restart.")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = 60 * 24

# An outside model must be asked for, not reached by accident: with a provider
# key present the old code posted victim text on every request. Off by default,
# and the triage path labels its own output so a reader knows what produced it.
LLM_ENABLED = os.getenv("LLM_ENABLED", "").strip().lower() in {"1", "true", "yes"}
# The stored provider key the anonymous citizen helper may use belongs to one
# account. BYOK rows are per owner, so the deployment names that owner here
# (default: the seeded admin).
LLM_KEY_OWNER = os.getenv("LLM_KEY_OWNER", "").strip() or os.getenv("SEED_ADMIN_EMAIL", "").strip() or "admin@cybernautics.in"

# Key for the audit HMAC chain. A digest without a key proves only that a row
# did not change by accident, not that nobody could recompute the chain.
AUDIT_HMAC_KEY = os.getenv("AUDIT_HMAC_KEY", "")

# Passphrase for provider keys held in Postgres. Any long random string works;
# the cipher derives a Fernet key from it. Without it a saved provider key could
# not be encrypted, so production refuses to start.
CREDENTIAL_ENCRYPTION_KEY = os.getenv("CREDENTIAL_ENCRYPTION_KEY", "")

POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "qnetra_enterprise")
POSTGRES_USER = os.getenv("POSTGRES_USER", "qnetra_admin")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "")
# No default password: a shared default in a committed file is a published
# credential. Local dev and Compose pass it in, and production refuses to start
# without it.
TRUSTED_PROXY_CIDRS = os.getenv("TRUSTED_PROXY_CIDRS", "127.0.0.1/32,::1/128")


def _normalise_driver(url: str) -> str:
    """Accept the URLs providers hand out (Neon/Render/Fly/Heroku) and force the
    psycopg2 driver, because that is the one in requirements.txt."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://") :]
    return url


def _database_url() -> str:
    explicit = (os.getenv("DATABASE_URL") or "").strip()
    if explicit:
        return _normalise_driver(explicit)
    # Managed hosts inject a single URL; everything else composes one from the
    # individual POSTGRES_* values (docker-compose, local dev).
    return (
        f"postgresql+psycopg2://{quote_plus(POSTGRES_USER)}:{quote_plus(POSTGRES_PASSWORD)}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
    )


USING_EXPLICIT_DATABASE_URL = bool((os.getenv("DATABASE_URL") or "").strip())
DATABASE_URL = _database_url()

if IS_PRODUCTION:
    _problems = []
    if not USING_EXPLICIT_DATABASE_URL and POSTGRES_HOST in {"localhost", "127.0.0.1", "::1"}:
        _problems.append(
            "DATABASE_URL (or POSTGRES_HOST) must point at a real Postgres server; the localhost default would silently write to nowhere"
        )
    if not AUDIT_HMAC_KEY:
        _problems.append("AUDIT_HMAC_KEY must be set: an unchained audit row is not defensible")
    if not CREDENTIAL_ENCRYPTION_KEY:
        _problems.append("CREDENTIAL_ENCRYPTION_KEY must be set: a provider key cannot be stored unencrypted")
    if not USING_EXPLICIT_DATABASE_URL and not POSTGRES_PASSWORD:
        _problems.append("POSTGRES_PASSWORD must be set (there is no default password)")
    if _problems:
        raise RuntimeError("Q-Netra production configuration invalid: " + "; ".join(_problems))

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
# No default password: a shared literal in the tree is a published credential.
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
if USE_NEO4J and not NEO4J_PASSWORD:
    raise RuntimeError("Q-Netra configuration invalid: NEO4J_PASSWORD must be set when QNETRA_USE_NEO4J is enabled")

ETHERSCAN_API_KEY = os.getenv("ETHERSCAN_API_KEY", "")
ALCHEMY_RPC_URL = os.getenv("ALCHEMY_RPC_URL", "")
TRONGRID_API_KEY = os.getenv("TRONGRID_API_KEY", "")
BITQUERY_API_KEY = os.getenv("BITQUERY_API_KEY", "")
BITQUERY_URL = os.getenv("BITQUERY_URL", "").strip()
