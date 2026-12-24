"""Migration 0018: demo/test rows get is_demo, real rows and the audit chain do not."""

import importlib.util
import json
import uuid
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import db  # noqa: E402
from app.models import AuditLogRow, Base, CaseRow, UserRow  # noqa: E402

pytestmark = pytest.mark.skipif(not db.ping()[0], reason="Postgres is not running")

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0018_demo_test_rows.py"
# Fixture hash for throwaway test accounts; not a credential.
FIXTURE_HASH = "fixture-hash"


def _load_migration():
    """Import the numbered migration module to call its backfill SQL directly."""
    spec = importlib.util.spec_from_file_location("migration_0018_demo_test_rows", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_temp_db():
    """Create an empty database with the current schema; return (name, admin, engine)."""
    name = f"qnetra_demo_rows_test_{uuid.uuid4().hex[:10]}"
    admin = create_engine(db.DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(db.DATABASE_URL.rsplit("/", 1)[0] + f"/{name}")
    Base.metadata.create_all(engine)
    return name, admin, engine


def _drop_temp_db(name: str, admin, engine) -> None:
    """Remove the throwaway database so the test leaves no rows behind."""
    engine.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def test_backfill_marks_only_demo_and_test_rows_once():
    name, admin, engine = _create_temp_db()
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    try:
        with factory() as session:
            for email in (
                "mock.citizen01@qnetra.test",
                "mock.owner11@qnetra.test",
                "mock.other12@qnetra.test",
                "victim.demo@citizen.in",
                "admin@cybernautics.in",
                "real.user@example.in",
            ):
                session.add(UserRow(email=email, role="Citizen", email_verified=True, password=FIXTURE_HASH))
            for case_id, email, created_by in (
                ("CYB-2026-102", "victim.demo@citizen.in", None),
                ("CYB-2026-104", "mock.citizen02@qnetra.test", None),
                ("CYB-2026-114", "mock.owner11@qnetra.test", "mock.owner11@qnetra.test"),
                ("CYB-2026-101", "victim.demo@citizen.in", None),
                ("CYB-2026-090", "real.user@example.in", None),
            ):
                data = {"case_id": case_id, "complainant": {"email": email}, "created_by_email": created_by}
                session.add(CaseRow(case_id=case_id, data=json.dumps(data)))
            session.add(
                AuditLogRow(
                    id="audit-1",
                    case_id="CYB-2026-090",
                    user_email="admin@cybernautics.in",
                    role="Lead Investigator",
                    action="CASE_VIEW",
                    details="unchanged",
                    timestamp_utc="2026-12-24T00:00:00Z",
                    payload_sha256="a" * 64,
                    prev_hash="0" * 64,
                )
            )
            session.commit()

        migration = _load_migration()
        with engine.begin() as conn:
            users, cases = migration.mark_demo_test_rows(conn)
        assert (users, cases) == (4, 3)

        # A second run finds nothing new: the mark is idempotent.
        with engine.begin() as conn:
            assert migration.mark_demo_test_rows(conn) == (0, 0)

        with factory() as session:
            marked_users = set(session.scalars(select(UserRow.email).where(UserRow.is_demo.is_(True))).all())
            assert marked_users == {
                "mock.citizen01@qnetra.test",
                "mock.owner11@qnetra.test",
                "mock.other12@qnetra.test",
                "victim.demo@citizen.in",
            }
            marked_cases = set(session.scalars(select(CaseRow.case_id).where(CaseRow.is_demo.is_(True))).all())
            assert marked_cases == {"CYB-2026-102", "CYB-2026-104", "CYB-2026-114"}
            assert session.scalar(select(func.count()).select_from(AuditLogRow)) == 1
            audit_row = session.get(AuditLogRow, "audit-1")
            assert audit_row is not None and audit_row.details == "unchanged"
    finally:
        _drop_temp_db(name, admin, engine)
