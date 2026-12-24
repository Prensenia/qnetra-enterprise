"""No signing key or seed password may live in the source tree."""

import inspect
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import db  # noqa: E402
from app.models import Base, UserRow  # noqa: E402
from app.security import verify_password  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
LITERALS = ("Admin@123", "Auditor@123", "Citizen@123", "cybernautics-qnetra-super-secret-jwt-key-2026")


def test_production_refuses_to_start_without_a_jwt_secret():
    env = {key: value for key, value in os.environ.items() if key != "JWT_SECRET_KEY"}
    # An empty value wins over any .env file load and keeps this test about one
    # missing variable only.
    env.update(
        {
            "APP_ENV": "production",
            "PYTHONPATH": str(BACKEND),
            "JWT_SECRET_KEY": "",
            "DATABASE_URL": "postgresql://user:pass@db.invalid:5432/qnetra",
            "AUDIT_HMAC_KEY": "test-audit-key",
            "CREDENTIAL_ENCRYPTION_KEY": "test-credential-key",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "JWT_SECRET_KEY" in result.stderr


def test_the_source_holds_no_password_or_previous_signing_key():
    source = inspect.getsource(db.seed_users) + inspect.getsource(db._seed_password)
    for literal in LITERALS:
        assert literal not in source
        assert literal not in Path(BACKEND / "app" / "config.py").read_text(encoding="utf-8")
    assert "SEED_ADMIN_PASSWORD" in source
    # P04-F01: no default Neo4j password in the source tree either, including
    # seed_neo4j.py (the old test checked config.py only and missed that file).
    sources = [BACKEND / "seed_neo4j.py", BACKEND / "seed_enterprise.py", *sorted((BACKEND / "app").rglob("*.py"))]
    for path in sources:
        assert "qnetra_neo4j_secure_2026" not in path.read_text(encoding="utf-8"), path


def test_neo4j_enabled_without_a_password_refuses_to_start():
    env = dict(os.environ)
    env.update(
        {
            "APP_ENV": "development",
            "PYTHONPATH": str(BACKEND),
            "QNETRA_USE_NEO4J": "1",
            "NEO4J_PASSWORD": "",
            "JWT_SECRET_KEY": "test-only-secret",
            "DATABASE_URL": "postgresql://user:pass@db.invalid:5432/qnetra",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "NEO4J_PASSWORD" in result.stderr


pytestmark_db = pytest.mark.skipif(not db.ping()[0], reason="Postgres is not running")


def _temp_database():
    name = f"qnetra_secret_test_{uuid.uuid4().hex[:10]}"
    admin = create_engine(db.DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(db.DATABASE_URL.rsplit("/", 1)[0] + f"/{name}")
    Base.metadata.create_all(engine)
    return name, admin, engine


@pytestmark_db
def test_the_seed_hashes_the_password_the_environment_supplied(monkeypatch):
    name, admin, engine = _temp_database()
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    try:
        monkeypatch.setattr(db, "SessionLocal", factory)
        monkeypatch.setattr(db, "APP_ENV", "test")
        monkeypatch.setenv("SEED_ADMIN_PASSWORD", "EnvOnly@9123")
        monkeypatch.setenv("SEED_AUDITOR_PASSWORD", "EnvAuditor@9123")
        monkeypatch.setenv("SEED_CITIZEN_PASSWORD", "EnvCitizen@9123")

        db.seed_users()

        with factory() as session:
            assert session.scalar(select(func.count()).select_from(UserRow)) == 3
            admin_row = session.get(UserRow, "admin@cybernautics.in")
            assert admin_row is not None
            assert verify_password(str(admin_row.password), "EnvOnly@9123")
            assert not verify_password(str(admin_row.password), "Admin@123")
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
