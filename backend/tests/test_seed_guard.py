"""The demo password guard is proven on an empty database, not read as code.

The shared development database is already seeded, so ``seed_users()`` returns
early there and proves nothing. Each test builds a throwaway Postgres database,
so "no demo account" means the function declined, not that a row already existed.
"""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import db  # noqa: E402
from app.models import Base, UserRow  # noqa: E402

pytestmark = pytest.mark.skipif(not db.ping()[0], reason="Postgres is not running")


def _create_temp_db():
    """Create an empty database and its schema; return (name, admin engine, engine)."""
    name = f"qnetra_seed_test_{uuid.uuid4().hex[:10]}"
    admin = create_engine(db.DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(db.DATABASE_URL.rsplit("/", 1)[0] + f"/{name}")
    Base.metadata.create_all(engine)
    return name, admin, engine


def _drop_temp_db(name: str, admin, engine) -> None:
    engine.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def test_production_seed_creates_no_demo_account(monkeypatch):
    name, admin, engine = _create_temp_db()
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    try:
        monkeypatch.setattr(db, "SessionLocal", factory)
        monkeypatch.setattr(db, "APP_ENV", "production")
        monkeypatch.delenv("SEED_DEMO_USERS", raising=False)

        db.seed_users()

        with factory() as session:
            assert session.scalar(select(func.count()).select_from(UserRow)) == 0
    finally:
        _drop_temp_db(name, admin, engine)


def test_a_demo_environment_still_seeds_so_the_guard_test_is_not_vacuous(monkeypatch):
    name, admin, engine = _create_temp_db()
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    try:
        monkeypatch.setattr(db, "SessionLocal", factory)
        monkeypatch.setattr(db, "APP_ENV", "test")
        monkeypatch.delenv("SEED_DEMO_USERS", raising=False)

        db.seed_users()

        with factory() as session:
            assert session.scalar(select(func.count()).select_from(UserRow)) == 3
    finally:
        _drop_temp_db(name, admin, engine)


def test_existing_seeded_accounts_are_verified_without_a_password_reset(monkeypatch):
    name, admin, engine = _create_temp_db()
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    try:
        with factory() as session:
            session.add(
                UserRow(
                    email="victim.demo@citizen.in",
                    password="original-hash",
                    role="Citizen",
                    name="Demo Victim",
                    agency="Chandigarh",
                    email_verified=False,
                )
            )
            session.commit()
        monkeypatch.setattr(db, "SessionLocal", factory)
        monkeypatch.setattr(db, "APP_ENV", "test")
        monkeypatch.setenv("SEED_ADMIN_PASSWORD", "TestAdmin@9123")
        monkeypatch.setenv("SEED_AUDITOR_PASSWORD", "TestAuditor@9123")
        monkeypatch.setenv("SEED_CITIZEN_PASSWORD", "TestCitizen@9123")

        db.seed_users()

        with factory() as session:
            row = session.get(UserRow, "victim.demo@citizen.in")
            assert row is not None
            assert row.email_verified is True
            assert row.password == "original-hash"
    finally:
        _drop_temp_db(name, admin, engine)


def test_production_repairs_existing_seeded_accounts_without_creating_demos(monkeypatch):
    name, admin, engine = _create_temp_db()
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    try:
        with factory() as session:
            session.add(
                UserRow(
                    email="victim.demo@citizen.in",
                    password="original-hash",
                    role="Citizen",
                    name="Demo Victim",
                    agency="Chandigarh",
                    email_verified=False,
                )
            )
            session.commit()
        monkeypatch.setattr(db, "SessionLocal", factory)
        monkeypatch.setattr(db, "APP_ENV", "production")
        monkeypatch.delenv("SEED_DEMO_USERS", raising=False)

        db.seed_users()

        with factory() as session:
            row = session.get(UserRow, "victim.demo@citizen.in")
            assert row is not None
            assert row.email_verified is True
            assert row.password == "original-hash"
            assert session.scalar(select(func.count()).select_from(UserRow)) == 1
    finally:
        _drop_temp_db(name, admin, engine)
