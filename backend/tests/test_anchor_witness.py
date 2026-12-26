"""Anchor witness CLI: an exported day must verify, and a rewritten one must not.

Runs the real script as a subprocess against a throwaway database — the way an
operator's cron job runs it — so the tests cover argument handling, exit codes
and output, not only the hashing functions. Never touches a dev database.
"""

import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app import db  # noqa: E402
from app.models import Base, ChainAnchor  # noqa: E402

pytestmark = pytest.mark.skipif(not db.ping()[0], reason="Postgres is not running")

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "anchor_witness.py"
DAY = "2026-12-20"
# A past day the fixtures write no anchors for, so the empty-day rules are pinned.
EMPTY_DAY = "2026-12-21"
# Fixture value for the export gate; not a credential.
TOKEN = "test-sink-token-not-a-secret"


def _anchor_rows():
    """Three anchors on DAY and one the day before, shaped as the app writes them.

    The earlier row proves the export reads only the requested UTC day.
    """
    return [
        ChainAnchor(
            sequence=41,
            case_id="CYB-2026-101",
            hmac="a" * 64,
            previous_hmac="0" * 64,
            timestamp_utc=f"{DAY}T09:00:00Z",
            audit_id="11111111-1111-1111-1111-111111111111",
        ),
        ChainAnchor(
            sequence=42,
            case_id="CYB-2026-101",
            hmac="b" * 64,
            previous_hmac="a" * 64,
            timestamp_utc=f"{DAY}T10:11:12.123456Z",
            audit_id="22222222-2222-2222-2222-222222222222",
        ),
        ChainAnchor(
            sequence=43,
            case_id="*",
            hmac="c" * 64,
            previous_hmac="b" * 64,
            timestamp_utc=f"{DAY}T23:59:59Z",
            audit_id="33333333-3333-3333-3333-333333333333",
        ),
        ChainAnchor(
            sequence=40,
            case_id="CYB-2026-094",
            hmac="9" * 64,
            previous_hmac="8" * 64,
            timestamp_utc="2026-12-19T23:00:00Z",
            audit_id="00000000-0000-0000-0000-000000000000",
        ),
    ]


def _documented_leaf(sequence, case_id, previous_hmac, hmac_hex, timestamp_utc, audit_id):
    """The leaf line pinned by docs/ANCHOR_WITNESS.md, hashed independently here.

    If the script's serialization ever drifts from the documented bytes, this
    recomputation makes the test fail instead of silently blessing a new format.
    """
    line = f"{sequence}|{case_id}|{previous_hmac}|{hmac_hex}|{timestamp_utc}|{audit_id}"
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


@pytest.fixture()
def witness_db():
    """A throwaway database with the schema and the four fixture anchors."""
    name = f"qnetra_anchor_witness_{uuid.uuid4().hex[:10]}"
    admin = create_engine(db.DATABASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(db.DATABASE_URL.rsplit("/", 1)[0] + f"/{name}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        session.add_all(_anchor_rows())
        session.commit()
    yield name, factory
    engine.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def _cli_env(db_name):
    """The operator environment for one run: the throwaway DB and a token.

    Every DB variable the parent process carries is stripped so the subprocess
    can only reach the throwaway database, never a dev or live one.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "DATABASE_URL",
            "POSTGRES_HOST",
            "POSTGRES_PORT",
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "ANCHOR_SINK_TOKEN",
        }
    }
    env["DATABASE_URL"] = db.DATABASE_URL.rsplit("/", 1)[0] + "/" + db_name
    env["ANCHOR_SINK_TOKEN"] = TOKEN
    return env


def _run(env, *arguments):
    """Run the witness CLI the way cron does, and capture output and exit code."""
    return subprocess.run([sys.executable, str(SCRIPT), *arguments], env=env, capture_output=True, text=True, timeout=120)


def _export(env, tmp_path, day=DAY):
    """Export one day's record and return (process, record path)."""
    record_path = tmp_path / f"witness-{day}.json"
    result = _run(env, "export", "--date", day, "--out", str(record_path))
    return result, record_path


def test_export_then_verify_passes_and_is_deterministic(witness_db, tmp_path):
    name, _factory = witness_db
    env = _cli_env(name)
    first, record_path = _export(env, tmp_path)
    assert first.returncode == 0, first.stderr
    record = json.loads(record_path.read_text(encoding="utf-8"))
    # Only the requested day: the 2026-12-19 anchor stays out of the record.
    assert record["count"] == 3
    assert (record["start_sequence"], record["end_sequence"]) == (41, 43)
    assert [leaf["sequence"] for leaf in record["leaves"]] == [41, 42, 43]
    # The leaves are the documented bytes, recomputed here independently.
    assert record["leaves"][0]["digest"] == _documented_leaf(
        41, "CYB-2026-101", "0" * 64, "a" * 64, f"{DAY}T09:00:00Z", "11111111-1111-1111-1111-111111111111"
    )
    assert record["leaves"][1]["digest"] == _documented_leaf(
        42, "CYB-2026-101", "a" * 64, "b" * 64, f"{DAY}T10:11:12.123456Z", "22222222-2222-2222-2222-222222222222"
    )
    assert record["leaves"][2]["digest"] == _documented_leaf(
        43, "*", "b" * 64, "c" * 64, f"{DAY}T23:59:59Z", "33333333-3333-3333-3333-333333333333"
    )
    # The root is pinned to a constant computed from the documented rule by
    # hand: export and verify share merkle_root(), so a consistent bug in the
    # pairwise or odd-level rule would otherwise pass every test here.
    assert record["merkle_root"] == "ad0cc79c78c8adb19c044d21fc50ba8060f5cf4bf4f5bd08be2725dd8a45e66a"

    # The same chain exports to the same bytes.
    again = tmp_path / "witness-again.json"
    repeat = _run(env, "export", "--date", DAY, "--out", str(again))
    assert repeat.returncode == 0, repeat.stderr
    assert again.read_bytes() == record_path.read_bytes()

    verdict = _run(env, "verify", "--record", str(record_path))
    assert verdict.returncode == 0, verdict.stderr
    assert verdict.stdout.splitlines()[0] == "PASS"


def test_a_rewritten_anchor_fails_at_its_sequence(witness_db, tmp_path):
    name, factory = witness_db
    env = _cli_env(name)
    exported, record_path = _export(env, tmp_path)
    assert exported.returncode == 0, exported.stderr
    expected_leaf = _documented_leaf(
        42, "CYB-2026-101", "a" * 64, "b" * 64, f"{DAY}T10:11:12.123456Z", "22222222-2222-2222-2222-222222222222"
    )
    with factory() as session:
        # The classic rewrite: the anchor row is edited to match a rewritten
        # audit row, so the in-database checks alone would stay green.
        session.execute(text("UPDATE chain_anchors SET case_id = 'CYB-2026-999' WHERE sequence = 42"))
        session.commit()
    verdict = _run(env, "verify", "--record", str(record_path))
    assert verdict.returncode == 1
    assert verdict.stdout.splitlines()[0] == "FAIL"
    assert "changed anchor at sequence 42" in verdict.stdout
    assert f"record leaf digest {expected_leaf}" in verdict.stdout


def test_a_deleted_anchor_is_reported_missing(witness_db, tmp_path):
    name, factory = witness_db
    env = _cli_env(name)
    exported, record_path = _export(env, tmp_path)
    assert exported.returncode == 0, exported.stderr
    with factory() as session:
        session.execute(text("DELETE FROM chain_anchors WHERE sequence = 43"))
        session.commit()
    verdict = _run(env, "verify", "--record", str(record_path))
    assert verdict.returncode == 1
    assert verdict.stdout.splitlines()[0] == "FAIL"
    assert "missing anchor at sequence 43" in verdict.stdout


def test_an_inserted_anchor_is_reported_extra(witness_db, tmp_path):
    name, factory = witness_db
    env = _cli_env(name)
    exported, record_path = _export(env, tmp_path)
    assert exported.returncode == 0, exported.stderr
    with factory() as session:
        session.execute(
            text(
                "INSERT INTO chain_anchors (sequence, case_id, hmac, previous_hmac, timestamp_utc, audit_id) "
                "VALUES (44, 'CYB-2026-101', :hmac, :prev, :ts, :audit_id)"
            ),
            {"hmac": "d" * 64, "prev": "c" * 64, "ts": f"{DAY}T23:59:59.5Z", "audit_id": "44444444-4444-4444-4444-444444444444"},
        )
        session.commit()
    verdict = _run(env, "verify", "--record", str(record_path))
    assert verdict.returncode == 1
    assert verdict.stdout.splitlines()[0] == "FAIL"
    assert "extra anchor at sequence 44" in verdict.stdout


def test_a_modified_record_file_fails_its_own_digest(witness_db, tmp_path):
    name, _factory = witness_db
    env = _cli_env(name)
    exported, record_path = _export(env, tmp_path)
    assert exported.returncode == 0, exported.stderr
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["merkle_root"] = "f" * 64
    forged = tmp_path / "witness-forged.json"
    forged.write_text(json.dumps(record, indent=2), encoding="utf-8")
    verdict = _run(env, "verify", "--record", str(forged))
    assert verdict.returncode == 1
    assert verdict.stdout.splitlines()[0] == "FAIL"
    assert "record file was modified after export" in verdict.stdout


def test_an_empty_day_exports_a_zero_count_record_that_verifies(witness_db, tmp_path):
    name, _factory = witness_db
    env = _cli_env(name)
    exported, record_path = _export(env, tmp_path, day=EMPTY_DAY)
    assert exported.returncode == 0, exported.stderr
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record["count"] == 0
    assert record["start_sequence"] is None and record["end_sequence"] is None
    assert record["leaves"] == []
    # Documented rule: the root of a day with no anchors is SHA-256 over no bytes.
    assert record["merkle_root"] == hashlib.sha256(b"").hexdigest()
    verdict = _run(env, "verify", "--record", str(record_path))
    assert verdict.returncode == 0, verdict.stderr
    assert verdict.stdout.splitlines()[0] == "PASS"


def test_stdout_writes_the_same_bytes_as_the_out_file(witness_db, tmp_path):
    name, _factory = witness_db
    env = _cli_env(name)
    exported, record_path = _export(env, tmp_path)
    assert exported.returncode == 0, exported.stderr
    piped = _run(env, "export", "--date", DAY, "--stdout")
    assert piped.returncode == 0, piped.stderr
    # The record is pure ASCII, so the decoded text re-encodes to the exact bytes.
    assert piped.stdout.encode("utf-8") == record_path.read_bytes()


def test_usage_errors_exit_2_with_one_clear_line_and_no_verdict(witness_db, tmp_path):
    name, _factory = witness_db
    env = _cli_env(name)
    results = []
    results.append(_run(env, "export", "--date", "2026-13-45", "--out", str(tmp_path / "a.json")))
    results.append(_run(env, "export", "--date", "2099-01-01", "--out", str(tmp_path / "b.json")))
    results.append(_run(env, "verify", "--record", str(tmp_path / "no-such-record.json")))
    exported, record_path = _export(env, tmp_path)
    assert exported.returncode == 0, exported.stderr
    results.append(_run(env, "verify", "--record", str(record_path), "--date", "2026-12-19"))
    for result in results:
        assert result.returncode == 2, result.stderr + result.stdout
        # One clear error line, no traceback, and never a PASS or FAIL verdict.
        assert result.stderr.strip() != ""
        assert result.stdout == ""
        assert "Traceback" not in result.stderr


def test_export_without_a_token_refuses_cleanly(witness_db, tmp_path):
    name, _factory = witness_db
    env = _cli_env(name)
    env.pop("ANCHOR_SINK_TOKEN")
    record_path = tmp_path / "witness-untokened.json"
    result = _run(env, "export", "--date", DAY, "--out", str(record_path))
    assert result.returncode == 2
    assert "ANCHOR_SINK_TOKEN" in result.stderr
    assert "Traceback" not in result.stderr + result.stdout
    assert not record_path.exists()
