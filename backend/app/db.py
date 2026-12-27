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

import json
import os
import stat
import time
import uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Iterable

from alembic import command
from alembic.config import Config
from sqlalchemy import cast, create_engine, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker

from .audit import GENESIS, audit_hmac, chain_order
from .config import APP_ENV, AUDIT_HMAC_KEY, DATABASE_URL
from .models import (
    ApiKeyRow,
    AuditLogRow,
    Base,
    CasePersonRow,
    CaseRow,
    CashoutHopRow,
    ChainAnchor,
    EvidenceBlob,
    RuntimeSettingRow,
    UserRow,
)
from .security import hash_password

BASE_DIR = Path(__file__).resolve().parents[1]  # backend/
MIGRATION_LOCK_KEY = 732405112
# One writer at a time recomputes the audit chain; a second writer waits for
# the first transaction to end instead of forking the chain.
AUDIT_CHAIN_LOCK_KEY = 732405113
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


def lock_evidence_blob(path: Path) -> None:
    """Local WORM stand-in: a stored blob is read-only after its first write."""
    os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def remove_blob(path: Path) -> None:
    """Remove a blob this request created, even after the read-only lock.

    A rolled-back upload left a read-only orphan on Windows because unlink
    refused a locked file; clearing the lock first makes cleanup possible.
    """
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        path.unlink(missing_ok=True)
    except OSError:
        pass


def evidence_db_enabled() -> bool:
    """True when evidence bytes are also stored in Postgres (EVIDENCE_STORAGE=db).

    Read per call, not at import, so a test or a restart can switch it without
    rebuilding the module. The default stays disk for local dev and tests.
    """
    return os.getenv("EVIDENCE_STORAGE", "disk").strip().lower() == "db"


def load_evidence_blob(evidence_id: str) -> bytes | None:
    """The stored bytes for one evidence row, or None when no DB copy exists."""
    with SessionLocal() as session:
        row = session.get(EvidenceBlob, evidence_id)
        return bytes(row.content) if row is not None else None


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


def get_user(email: str | None) -> dict[str, Any] | None:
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
            "email_verified": bool(row.email_verified),
            "is_demo": bool(row.is_demo),
        }


def get_case(case_id: str) -> dict[str, Any] | None:
    """Read one case document from Postgres: the database is the truth, not a
    process cache, so a second worker sees the same case."""
    with SessionLocal() as session:
        data = session.scalar(select(CaseRow.data).where(CaseRow.case_id == case_id))
    return json.loads(data) if data else None


def case_is_demo(case_id: str) -> bool:
    """The is_demo mark of one case row, without loading the document.

    The mark lives on the row, not in the JSON, so a case detail read can keep
    the demo queue and the real queue apart.
    """
    with SessionLocal() as session:
        return bool(session.scalar(select(CaseRow.is_demo).where(CaseRow.case_id == case_id)))


def list_cases(demo: bool | None = None) -> list[dict[str, Any]]:
    """Read case documents from Postgres for a list or summary route.

    demo scopes the read to the is_demo mark: True returns demo rows only,
    False real rows only, and None (the default) every row for the internal
    callers that resolve a wallet across the whole store.
    """
    stmt = select(CaseRow.data)
    if demo is not None:
        stmt = stmt.where(CaseRow.is_demo.is_(demo))
    with SessionLocal() as session:
        rows = session.scalars(stmt).all()
    return [json.loads(data) for data in rows]


def page_cases(
    role: str, email: str, limit: int, offset: int, require_creator: bool = False, demo: bool = False
) -> tuple[list[dict[str, Any]], int]:
    """Read one page of citizen complaints from Postgres, filtered and ordered in SQL.

    The queue grows with the case load, so loading every document and slicing it
    in Python made each request cost the whole table. Postgres returns only the
    requested page plus the total count for the audit line. A demo session gets
    demo rows only and a real session never gets them, so the showcase queue and
    the live queue cannot mix.
    """
    # Build the filter with SQLAlchemy expressions and bound parameters, so no
    # SQL text is assembled from variables. A complainant that is missing or JSON
    # null is excluded, exactly as before.
    data = cast(CaseRow.data, JSONB)
    complainant = data["complainant"]
    filters = [func.coalesce(func.jsonb_typeof(complainant), "null") != "null", CaseRow.is_demo.is_(bool(demo))]
    if role == "citizen":
        filters.append(func.lower(func.coalesce(complainant["email"].astext, "")) == (email or "").lower())
        # An unverified account lists only complaints it filed while signed in.
        if require_creator:
            filters.append(func.lower(func.coalesce(data["created_by_email"].astext, "")) == (email or "").lower())
    order_by = (
        func.coalesce(data["created_at"].astext, "").desc(),
        func.coalesce(data["case_id"].astext, "").desc(),
    )
    with SessionLocal() as session:
        total = int(session.scalar(select(func.count()).select_from(CaseRow).where(*filters)) or 0)
        rows = session.scalars(select(CaseRow.data).where(*filters).order_by(*order_by).limit(limit).offset(offset)).all()
    return [json.loads(row) for row in rows], total


def shared_node_cases(case_id: str, node_ids: set[str]) -> dict[str, list[str]]:
    """Other case ids that share any node id, grouped by case in one SQL query.

    Cases live as JSON documents, so the old route loaded every case to compare
    node ids in Python. Postgres expands the node array and returns only the
    matching rows.
    """
    if not node_ids:
        return {}
    with SessionLocal() as session:
        rows = session.execute(
            text(
                """
                SELECT c.case_id, n->>'id' AS node_id
                FROM cases c
                CROSS JOIN LATERAL jsonb_array_elements(
                    COALESCE(CAST(c.data AS jsonb)->'nodes', '[]'::jsonb)
                ) AS n
                WHERE c.case_id <> :case_id
                  AND n->>'id' IN (SELECT jsonb_array_elements_text(CAST(:ids AS jsonb)))
                """
            ),
            {"case_id": case_id, "ids": json.dumps(sorted(node_ids))},
        ).all()
    shared: dict[str, list[str]] = {}
    for row_case, node_id in rows:
        shared.setdefault(str(row_case), []).append(str(node_id))
    return shared


def sweep_stale_parts(max_age_seconds: int = 3600) -> int:
    """Remove leftover .part upload files from a crashed write at startup."""
    if not EVIDENCE_DIR.exists():
        return 0
    cutoff = time.time() - max_age_seconds
    removed = 0
    for path in EVIDENCE_DIR.glob(".*.part"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def list_api_keys() -> list[dict[str, Any]]:
    """Read issued machine keys from Postgres; only the prefix is ever shown."""
    with SessionLocal() as session:
        rows = session.scalars(select(ApiKeyRow).order_by(ApiKeyRow.created_at)).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "key_prefix": (row.key_sha256 or "")[:12],
            "created_at": row.created_at,
            "revoked": bool(row.revoked),
        }
        for row in rows
    ]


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


def _seed_password(env_name: str, role: str) -> str:
    """A seed password must come from the environment.

    A literal in the source would be a known password for every deployment, and
    printing a generated value to stdout leaks it into deploy logs. The operator
    sets the variable; a missing value stops the seed with a clear message.
    """
    value = os.getenv(env_name, "").strip()
    if not value:
        raise RuntimeError(f"[seed] {env_name} is required to create {role}; set it and restart")
    return value


DEMO_LOGIN_SETTING_KEY = "demo_login_enabled"


def demo_login_enabled() -> bool:
    """Say whether demo sign-in is on: env flag, dev/test, or the DB switch.

    With no written switch a production deployment stays OFF: the demo officer
    shares the intake unit's agency, so an open demo route would read every real
    complaint. An operator turns it on explicitly — the env flag below or the
    admin route, which writes this row — for a live showcase.
    """
    if os.getenv("DEMO_LOGIN_ENABLED", "").strip() == "1":
        return True
    if APP_ENV.strip().lower() in {"development", "dev", "test"}:
        return True
    with SessionLocal() as session:
        row = session.get(RuntimeSettingRow, DEMO_LOGIN_SETTING_KEY)
    if row is None:
        # No operator has written the switch, so production keeps demo mode off.
        return False
    return str(row.value).strip().lower() in {"1", "true", "yes", "on"}


def set_demo_login_enabled(enabled: bool, updated_by: str) -> bool:
    """Write the demo-mode switch with who changed it and when."""
    stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with SessionLocal() as session:
        row = session.get(RuntimeSettingRow, DEMO_LOGIN_SETTING_KEY)
        if row is None:
            row = RuntimeSettingRow(key=DEMO_LOGIN_SETTING_KEY, value="0", updated_by="", updated_at=stamp)
            session.add(row)
        row.value = "1" if enabled else "0"
        row.updated_by = updated_by
        row.updated_at = stamp
        session.commit()
    return enabled


def seed_users() -> None:
    """Repair seeded accounts on every environment, and create demo accounts only where allowed."""
    demo_allowed = APP_ENV.strip().lower() in {"development", "dev", "test"} or os.getenv("SEED_DEMO_USERS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    admin_email = os.getenv("SEED_ADMIN_EMAIL", "").strip() or "admin@cybernautics.in"
    seeded_emails = (admin_email, "auditor@cybernautics.in", "victim.demo@citizen.in")
    with SessionLocal() as session:
        if session.scalar(select(UserRow.email).limit(1)):
            # Existing installs can predate verification on the seeded accounts.
            # Restore the flag on those exact operator-created rows in every
            # environment; leave passwords, roles and every other user untouched.
            # One query for all seeded emails instead of one query per email.
            rows = session.scalars(select(UserRow).where(UserRow.email.in_(seeded_emails))).all()
            changed = False
            for row in rows:
                if not row.email_verified:
                    row.email_verified = True
                    changed = True
            if changed:
                session.commit()
            return
        if not demo_allowed:
            # Production asks for its first admin; it does not ship one.
            return
        seed = [
            (
                admin_email,
                hash_password(_seed_password("SEED_ADMIN_PASSWORD", "the admin")),
                "Lead Investigator",
                "Admin User",
                "BADGE-001",
                "Cyber Cell Chandigarh",
                False,
            ),
            (
                "auditor@cybernautics.in",
                hash_password(_seed_password("SEED_AUDITOR_PASSWORD", "the auditor")),
                "Auditor",
                "Auditor User",
                "BADGE-002",
                "FIU-IND Sandbox",
                False,
            ),
            (
                "victim.demo@citizen.in",
                hash_password(_seed_password("SEED_CITIZEN_PASSWORD", "the demo citizen")),
                "Citizen",
                "Demo Victim",
                "",
                "Chandigarh",
                # The seeded demo victim is a mock account: it must carry the
                # same is_demo mark the migration backfilled on live.
                True,
            ),
        ]
        # The seeded accounts are created by the operator, so their addresses are
        # treated as proved; a public registration is not.
        session.add_all(
            UserRow(email=email, password=hashed, role=role, name=name, badge=badge, agency=agency, email_verified=True, is_demo=is_demo)
            for email, hashed, role, name, badge, agency, is_demo in seed
        )
        session.commit()


def append_audit_row(session, case_id: str, user_email: str, role: str, action: str, details: str, client_ip: str = "") -> dict[str, Any]:
    """Insert the chained audit row and its anchor on this transaction.

    The key is required: an unkeyed digest can be recomputed by anyone who edits
    a row, so it proves nothing in court.
    """
    if not AUDIT_HMAC_KEY:
        raise RuntimeError("AUDIT_HMAC_KEY is not set: refusing to write an unchained audit row")
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": AUDIT_CHAIN_LOCK_KEY})
    last = session.scalars(select(AuditLogRow).order_by(AuditLogRow.timestamp_utc.desc(), AuditLogRow.id.desc()).limit(1)).first()
    previous = str(last.payload_sha256) if last is not None else GENESIS
    entry = {
        "id": str(uuid.uuid4()),
        "case_id": case_id,
        "user_email": user_email,
        "role": role,
        "client_ip": client_ip or "",
        "action": action,
        "details": details,
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "prev_hash": previous,
    }
    entry["payload_sha256"] = audit_hmac(entry, AUDIT_HMAC_KEY)
    sequence = int(session.scalar(select(func.max(ChainAnchor.sequence))) or 0) + 1
    session.add(
        AuditLogRow(
            id=entry["id"],
            case_id=entry["case_id"],
            user_email=entry["user_email"],
            role=entry["role"],
            client_ip=entry["client_ip"],
            action=entry["action"],
            details=entry["details"],
            timestamp_utc=entry["timestamp_utc"],
            payload_sha256=entry["payload_sha256"],
            prev_hash=entry["prev_hash"],
            digest_scheme="hmac",
        )
    )
    session.add(
        ChainAnchor(
            sequence=sequence,
            case_id=case_id,
            hmac=entry["payload_sha256"],
            previous_hmac=previous,
            timestamp_utc=entry["timestamp_utc"],
            audit_id=entry["id"],
        )
    )
    return entry


def commit_case_event(
    case: dict[str, Any] | None = None,
    evidence: Any = None,
    evidence_blob: Any = None,
    audit: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Write a case change, its evidence row and its audit row in one transaction.

    A caller either gets all three rows or none. The exception is re-raised after
    the rollback, so a route can turn it into a 5xx instead of a half-written case.
    """
    entry: dict[str, Any] | None = None
    with SessionLocal() as session:
        try:
            if case is not None:
                upsert(session, CaseRow, {"case_id": case["case_id"], "data": json.dumps(case)}, key="case_id")
            if evidence is not None:
                session.add(evidence)
                if evidence_blob is not None:
                    # Flush the parent row first: the blob row points at its id.
                    session.flush()
            if evidence_blob is not None:
                session.add(evidence_blob)
            if audit is not None:
                entry = append_audit_row(session, **audit)
            session.commit()
        except Exception:
            session.rollback()
            raise
    # The in-memory copy is a cache, filled only after the commit lands.
    from .store import AUDIT_LOGS, CASES

    if case is not None:
        CASES[case["case_id"]] = case
    if entry is not None:
        AUDIT_LOGS.append(entry)
    return entry


def commit_record(row: Any, audit: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Insert one ORM row and its audit row in one transaction.

    A record that exists without its ledger entry, or an entry that names a
    record that never landed, is not allowed. Used by report, person and
    cash-out hop writes.
    """
    entry: dict[str, Any] | None = None
    with SessionLocal() as session:
        try:
            session.add(row)
            if audit is not None:
                entry = append_audit_row(session, **audit)
            session.commit()
        except Exception:
            session.rollback()
            raise
    # The in-memory ledger is a cache, filled only after the commit lands.
    if entry is not None:
        from .store import AUDIT_LOGS

        AUDIT_LOGS.append(entry)
    return entry


def commit_report_event(report: Any, audit: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Write a generated report row and its audit row in one transaction."""
    return commit_record(report, audit)


def load_case_persons(case_id: str) -> list[dict[str, Any]]:
    """Read the person records of one case, for scoring and trail answers."""
    if not case_id:
        return []
    with SessionLocal() as session:
        rows = session.scalars(
            select(CasePersonRow).where(CasePersonRow.case_id == case_id).order_by(CasePersonRow.created_at, CasePersonRow.id)
        ).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "role": row.role,
            "linked_node_ids": json.loads(row.linked_node_ids or "[]"),
            "phones": json.loads(row.phones or "[]"),
            "upi_ids": json.loads(row.upi_ids or "[]"),
            "bank_account": row.bank_account,
        }
        for row in rows
    ]


def load_case_cashout_hops(case_id: str) -> list[dict[str, Any]]:
    """Read the cash-out hops of one case, for scoring, analysis and trail answers."""
    if not case_id:
        return []
    from .cashout import hop_to_dict

    with SessionLocal() as session:
        rows = session.scalars(
            select(CashoutHopRow).where(CashoutHopRow.case_id == case_id).order_by(CashoutHopRow.created_at, CashoutHopRow.id)
        ).all()
    return [hop_to_dict(row) for row in rows]


def _audit_row(row: AuditLogRow) -> dict[str, Any]:
    """Shape one stored audit row for the verifier without changing values."""
    return {
        "id": row.id,
        "case_id": row.case_id,
        "user_email": row.user_email or "",
        "role": row.role or "",
        "client_ip": row.client_ip or "",
        "action": row.action or "",
        "details": row.details or "",
        "timestamp_utc": row.timestamp_utc or "",
        "payload_sha256": row.payload_sha256 or "",
        "prev_hash": row.prev_hash or "",
        "digest_scheme": row.digest_scheme or "hmac",
    }


def load_audit_rows() -> list[dict[str, Any]]:
    """The whole ledger as stored, in chain order, for a verifier.

    Read from the table rather than the process cache: a row edited in the
    database has to fail the check, and a cached copy would hide it.
    """
    with SessionLocal() as session:
        rows = session.scalars(select(AuditLogRow).order_by(AuditLogRow.timestamp_utc, AuditLogRow.id)).all()
    loaded = [_audit_row(row) for row in rows]
    return [dict(row) for row in chain_order(loaded)]


def _anchor_row(row: ChainAnchor) -> dict[str, Any]:
    """Shape one stored anchor row for the verifier."""
    return {
        "sequence": int(row.sequence),
        "case_id": row.case_id or "",
        "hmac": row.hmac or "",
        "previous_hmac": row.previous_hmac or "",
        "timestamp_utc": row.timestamp_utc or "",
        "audit_id": row.audit_id or "",
    }


def load_chain_anchors() -> list[dict[str, Any]]:
    """The independent anchor table in sequence order, for a verifier."""
    with SessionLocal() as session:
        rows = session.scalars(select(ChainAnchor).order_by(ChainAnchor.sequence)).all()
    return [_anchor_row(row) for row in rows]


def load_audit_ledger() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Read the ledger and its anchors from one consistent snapshot.

    A writer commits the audit row and its anchor together under
    AUDIT_CHAIN_LOCK_KEY. Reading the two tables in two sessions let a write
    land between the reads: the ledger then had one more row than its anchor
    snapshot, and the verifier reported a chain that was not verified even
    though both writes succeeded. A shared lock on the same key blocks writers
    until this transaction ends, so both reads see the same committed state.
    """
    with SessionLocal() as session:
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": AUDIT_CHAIN_LOCK_KEY})
        rows = session.scalars(select(AuditLogRow).order_by(AuditLogRow.timestamp_utc, AuditLogRow.id)).all()
        anchors = session.scalars(select(ChainAnchor).order_by(ChainAnchor.sequence)).all()
        loaded = [_audit_row(row) for row in rows]
        return [dict(row) for row in chain_order(loaded)], [_anchor_row(row) for row in anchors]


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
    "get_case",
    "list_cases",
    "page_cases",
    "shared_node_cases",
    "sweep_stale_parts",
    "list_api_keys",
    "next_case_sequence",
    "EVIDENCE_DIR",
    "lock_evidence_blob",
    "remove_blob",
    "evidence_db_enabled",
    "load_evidence_blob",
    "Base",
    "commit_case_event",
    "commit_record",
    "commit_report_event",
    "load_case_persons",
    "load_case_cashout_hops",
    "append_audit_row",
    "load_audit_rows",
    "load_chain_anchors",
    "load_audit_ledger",
)
