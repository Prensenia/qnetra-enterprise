"""Postgres engine and schema management.

The demo used to open a repo-local SQLite file (``qnetra.db``) with raw
``sqlite3`` connections, so a redeploy started from an empty file and two
instances could never agree. This module replaces it with one SQLAlchemy engine
pointed at Postgres, and moves the schema out of ``CREATE TABLE IF NOT EXISTS``
strings into Alembic migrations under ``backend/alembic/versions``.

``init_db()`` applies migrations on boot under a Postgres advisory lock, so a
freshly provisioned database comes up with the right tables and a rolling
deploy cannot race itself.
"""

import os
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from .config import DATABASE_URL
from .models import Base, UserRow
from .security import hash_password

BASE_DIR = Path(__file__).resolve().parents[1]  # backend/
MIGRATION_LOCK_KEY = 732405112
EVIDENCE_DIR = Path(os.getenv("EVIDENCE_DIR", str(BASE_DIR / "evidence_store")))

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
    pool_recycle=1800,
    echo=os.getenv("SQL_ECHO", "").strip().lower() in {"1", "true", "yes"},
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def alembic_config() -> Config:
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
    # ConfigParser interpolation: a literal % in a password has to be doubled.
    cfg.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    return cfg


def _upgrade_with_retry(attempts: int = 5, delay: float = 2.0) -> None:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            command.upgrade(alembic_config(), "head")
            return
        except Exception as exc:  # managed Postgres may still be warming up
            last_error = exc
            print(f"[db] migration attempt {attempt}/{attempts} failed: {exc}")
            if attempt < attempts:
                time.sleep(delay)
    raise RuntimeError(f"database migrations failed: {last_error}")


def run_migrations() -> None:
    if engine.dialect.name != "postgresql":
        _upgrade_with_retry()
        return
    lock_conn = engine.connect()
    try:
        lock_conn.exec_driver_sql(f"SELECT pg_advisory_lock({MIGRATION_LOCK_KEY})")
        _upgrade_with_retry()
    finally:
        try:
            lock_conn.exec_driver_sql(f"SELECT pg_advisory_unlock({MIGRATION_LOCK_KEY})")
        finally:
            lock_conn.close()


def init_db() -> None:
    run_migrations()


def ping() -> tuple[bool, str | None]:
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        return True, None
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"[:200]


def get_user(email: str | None) -> dict[str, str] | None:
    """Read the account row on every call: a role change or a deletion has to
    take effect on the next request, not on the next restart."""
    if not email:
        return None
    with SessionLocal() as session:
        row = session.get(UserRow, email)
        if row is None:
            return None
        return {
            "email": str(row.email),
            "password": str(row.password),
            "role": str(row.role),
            "name": str(row.name or ""),
            "badge": str(row.badge or ""),
            "agency": str(row.agency or ""),
        }


def next_case_sequence() -> int:
    """Monotonic case number from a Postgres sequence, so two concurrent
    complaints can never be handed the same id."""
    with engine.connect() as conn:
        return int(conn.exec_driver_sql("SELECT nextval('qnetra_case_seq')").scalar_one())


def upsert(session, model, values: dict[str, Any], key: str = "id") -> None:
    """INSERT ... ON CONFLICT DO UPDATE — replaces SQLite's INSERT OR REPLACE."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    stmt = pg_insert(model).values(**values)
    updates = {k: v for k, v in values.items() if k != key}
    if updates:
        session.execute(stmt.on_conflict_do_update(index_elements=[key], set_=updates))
    else:
        session.execute(stmt.on_conflict_do_nothing(index_elements=[key]))


def seed_users() -> None:
    seed = [
        ("admin@cybernautics.in", hash_password("Admin@123"), "Lead Investigator", "Admin User", "BADGE-001", "Cyber Cell Chandigarh"),
        ("auditor@cybernautics.in", hash_password("Auditor@123"), "Auditor", "Auditor User", "BADGE-002", "FIU-IND Sandbox"),
        ("victim.demo@citizen.in", hash_password("Citizen@123"), "Citizen", "Demo Victim", "", "Chandigarh"),
    ]
    with SessionLocal() as session:
        if session.scalar(select(UserRow.email).limit(1)):
            return
        session.add_all(
            UserRow(email=email, password=hashed, role=role, name=name, badge=badge, agency=agency)
            for email, hashed, role, name, badge, agency in seed
        )
        session.commit()


def new_id() -> str:
    return str(uuid.uuid4())


__all__: Iterable[str] = (
    "engine",
    "SessionLocal",
    "init_db",
    "run_migrations",
    "seed_users",
    "ping",
    "upsert",
    "new_id",
    "get_user",
    "next_case_sequence",
    "EVIDENCE_DIR",
    "Base",
)
