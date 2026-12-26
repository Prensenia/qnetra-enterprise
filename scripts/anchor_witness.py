#!/usr/bin/env python3
"""Daily external anchor witness for the Q-Netra audit chain.

The audit chain and its anchor table live in the same Postgres as the evidence,
so anyone who can write to that database can rewrite a row, its digest and its
anchor together and the in-app verification still passes, because it reads both
tables from the same place. This tool pins one UTC day of ``chain_anchors``
into a small JSON record (one leaf digest per anchor plus a Merkle root) that
the operator publishes off-box. ``verify`` later recomputes the day from the
current database and says whether the chain still matches the published record.
The design and the exact hashed bytes are documented in docs/ANCHOR_WITNESS.md.

Standard library only, except the Postgres driver psycopg2 that the backend
already ships in backend/requirements.txt — run it with the repository Python
environment. It only runs SELECTs and never talks to any third-party service;
publishing the exported record is the operator's job.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

SCHEMA = "qnetra-anchor-witness-v1"
# Anchors store an ISO-8601 UTC timestamp, so one UTC day is its first 10 chars.
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# The documented root of a day with no anchors: SHA-256 over zero bytes.
EMPTY_ROOT = hashlib.sha256(b"").hexdigest()

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

EXIT_CODES_HELP = """\
exit codes (for cron and Task Scheduler):
  0  export wrote the record, or verification PASSed
  1  verification FAILed: the chain no longer matches the record (missing,
     changed or extra anchors), or the record fails its own integrity check
  2  usage or configuration error: bad arguments, malformed or future date,
     missing ANCHOR_SINK_TOKEN, unreachable database, unreadable record file"""


class UsageError(Exception):
    """A condition the operator must fix before the tool can run (exit 2)."""


@dataclass(frozen=True)
class Anchor:
    """One ``chain_anchors`` row, shaped exactly as the witness hashes it."""

    sequence: int
    case_id: str
    previous_hmac: str
    hmac: str
    timestamp_utc: str
    audit_id: str


def connect_url() -> str:
    """Compose the Postgres URL from the same env vars the backend reads.

    ``DATABASE_URL`` wins; otherwise the POSTGRES_* pieces compose a URL with
    the same defaults as ``app.config``. SQLAlchemy driver suffixes are
    stripped because plain psycopg2 builds the connection here.
    """
    explicit = (os.getenv("DATABASE_URL") or "").strip()
    if explicit:
        if explicit.startswith("postgres://"):
            explicit = "postgresql://" + explicit[len("postgres://") :]
        if explicit.startswith("postgresql+psycopg2://"):
            explicit = "postgresql://" + explicit[len("postgresql+psycopg2://") :]
        return explicit
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    dbname = os.getenv("POSTGRES_DB", "qnetra_enterprise")
    user = os.getenv("POSTGRES_USER", "qnetra_admin")
    password = os.getenv("POSTGRES_PASSWORD", "")
    return f"postgresql://{quote_plus(user)}:{quote_plus(password)}@{host}:{port}/{dbname}"


def load_day_anchors(day: str) -> list[Anchor]:
    """Read one UTC day of ``chain_anchors`` in sequence order (SELECT only).

    Read straight from the table, never a cache, so an edit in the database is
    what verification sees.
    """
    try:
        import psycopg2
    except ImportError as exc:
        raise UsageError(
            "the Postgres driver psycopg2 is not importable; run this script with the repository Python environment (backend/requirements.txt already provides it)"
        ) from exc
    query = (
        "SELECT sequence, case_id, previous_hmac, hmac, timestamp_utc, audit_id "
        "FROM chain_anchors WHERE substr(timestamp_utc, 1, 10) = %s ORDER BY sequence"
    )
    try:
        conn = psycopg2.connect(connect_url())
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, (day,))
                rows = cursor.fetchall()
        finally:
            conn.close()
    except Exception as exc:
        # A database that cannot be read is an environment problem for the
        # operator to fix, never a tamper verdict.
        raise UsageError(f"cannot read chain_anchors from the database: {exc}") from exc
    return [
        Anchor(
            sequence=int(row[0]),
            case_id=str(row[1] or ""),
            previous_hmac=str(row[2] or ""),
            hmac=str(row[3] or ""),
            timestamp_utc=str(row[4] or ""),
            audit_id=str(row[5] or ""),
        )
        for row in rows
    ]


def anchor_line(anchor: Anchor) -> str:
    """The exact bytes hashed for one anchor; fixed by docs/ANCHOR_WITNESS.md."""
    return "|".join((str(anchor.sequence), anchor.case_id, anchor.previous_hmac, anchor.hmac, anchor.timestamp_utc, anchor.audit_id))


def leaf_digest(anchor: Anchor) -> str:
    """SHA-256 of the documented leaf line; the per-anchor value the record pins."""
    return hashlib.sha256(anchor_line(anchor).encode("utf-8")).hexdigest()


def merkle_root(leaves: list[str]) -> str:
    """Pairwise SHA-256 root over the day's leaf digests, in sequence order.

    An odd level pairs its last digest with itself; the empty day is the hash
    of no bytes at all. Both rules are pinned in docs/ANCHOR_WITNESS.md so any
    third party recomputes the same root.
    """
    if not leaves:
        return EMPTY_ROOT
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [hashlib.sha256((level[i] + level[i + 1]).encode("ascii")).hexdigest() for i in range(0, len(level), 2)]
    return level[0]


def record_digest(record: dict[str, Any]) -> str:
    """SHA-256 over the canonical record body, without the digest itself.

    Sorted keys and compact separators make the bytes identical on every
    machine, so a later reader can recompute it and catch an edited file.
    """
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_record(day: str, anchors: list[Anchor]) -> dict[str, Any]:
    """Assemble the day's witness record; no export-time field, so the same
    chain always produces the same bytes."""
    leaves = [{"sequence": anchor.sequence, "digest": leaf_digest(anchor)} for anchor in anchors]
    record: dict[str, Any] = {
        "schema": SCHEMA,
        "date_utc": day,
        "start_sequence": anchors[0].sequence if anchors else None,
        "end_sequence": anchors[-1].sequence if anchors else None,
        "count": len(anchors),
        "merkle_root": merkle_root([str(leaf["digest"]) for leaf in leaves]),
        "leaves": leaves,
    }
    record["record_sha256"] = record_digest(record)
    return record


def check_calendar_day(value: str) -> None:
    """Reject anything that is not a real YYYY-MM-DD calendar date."""
    if not DATE_PATTERN.match(value):
        raise UsageError(f"dates must be YYYY-MM-DD in UTC (got {value!r})")
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise UsageError(f"{value!r} is not a real calendar date") from exc


def parse_day(value: str) -> str:
    """Validate one UTC day for export; a future day has no anchors to pin."""
    check_calendar_day(value)
    if datetime.strptime(value, "%Y-%m-%d").date() > datetime.now(timezone.utc).date():
        raise UsageError(f"--date {value} is in the future; witness a UTC day that has already begun")
    return value


def load_record(path: str) -> dict[str, Any]:
    """Read and shape-check one exported record; a broken file is a usage error.

    Structural problems (missing fields, wrong schema, non-hex digests) mean
    the file is not a witness record at all. Semantic checks — a modified
    record or a root that does not match its leaves — happen in verify and
    count as FAIL, not usage errors.
    """
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UsageError(f"cannot read the witness record {path}: {exc}") from exc
    try:
        record = json.loads(raw)
    except ValueError as exc:
        raise UsageError(f"the witness record {path} is not valid JSON: {exc}") from exc
    if not isinstance(record, dict):
        raise UsageError(f"the witness record {path} is not a JSON object")
    required = ("schema", "date_utc", "start_sequence", "end_sequence", "count", "merkle_root", "leaves", "record_sha256")
    missing = [key for key in required if key not in record]
    if missing:
        raise UsageError(f"the witness record {path} is missing fields: {', '.join(missing)}")
    if record["schema"] != SCHEMA:
        raise UsageError(f"the witness record {path} has schema {record['schema']!r}, expected {SCHEMA!r}")
    check_calendar_day(str(record["date_utc"]))
    leaves = record["leaves"]
    if not isinstance(leaves, list) or not all(isinstance(leaf, dict) and set(leaf) == {"sequence", "digest"} for leaf in leaves):
        raise UsageError(f"the witness record {path} has malformed leaves")
    for leaf in leaves:
        if (
            not isinstance(leaf["sequence"], int)
            or not isinstance(leaf["digest"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", leaf["digest"])
        ):
            raise UsageError(f"the witness record {path} has a malformed leaf at sequence {leaf.get('sequence')!r}")
    if not isinstance(record["count"], int) or isinstance(record["count"], bool) or record["count"] != len(leaves):
        raise UsageError(f"the witness record {path} says count {record['count']} but carries {len(leaves)} leaves")
    sequences = [leaf["sequence"] for leaf in leaves]
    if sequences != sorted(sequences) or len(set(sequences)) != len(sequences):
        raise UsageError(f"the witness record {path} has leaves out of sequence order")
    if leaves:
        if record["start_sequence"] != sequences[0] or record["end_sequence"] != sequences[-1]:
            raise UsageError(f"the witness record {path} has a sequence range that disagrees with its leaves")
    elif record["start_sequence"] is not None or record["end_sequence"] is not None:
        raise UsageError(f"the witness record {path} has a sequence range but no leaves")
    for key in ("merkle_root", "record_sha256"):
        if not isinstance(record[key], str) or not re.fullmatch(r"[0-9a-f]{64}", record[key]):
            raise UsageError(f"the witness record {path} has a malformed {key}")
    return record


def cmd_export(args: argparse.Namespace) -> int:
    day = parse_day(str(args.date))
    # The token gates publication. It is never printed, never stored in the
    # record and has no default; an empty value stops the export.
    token = os.getenv("ANCHOR_SINK_TOKEN", "")
    if not token.strip():
        print(
            "error: ANCHOR_SINK_TOKEN is not set or is empty; it authorises every witness export and there is no default",
            file=sys.stderr,
        )
        return EXIT_USAGE
    record = build_record(day, load_day_anchors(day))
    text = json.dumps(record, indent=2, ensure_ascii=True) + "\n"
    if args.stdout:
        # Binary write so a redirected stdout carries the same bytes as --out
        # (text mode would translate LF to CRLF on Windows); the text fallback
        # covers a replaced stdout that has no buffer.
        buffer = getattr(sys.stdout, "buffer", None)
        if buffer is not None:
            buffer.write(text.encode("utf-8"))
        else:
            sys.stdout.write(text)
        return EXIT_OK
    out_path = Path(str(args.out))
    try:
        out_path.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise UsageError(f"cannot write the witness record {out_path}: {exc}") from exc
    print(f"exported {day}: {record['count']} anchors, root {record['merkle_root']} -> {out_path}")
    return EXIT_OK


def cmd_verify(args: argparse.Namespace) -> int:
    record = load_record(str(args.record))
    day = str(record["date_utc"])
    if args.date and str(args.date) != day:
        raise UsageError(f"the record covers {day}, not {args.date}")

    # First the record itself: has the file changed since export?
    expected = record_digest(record)
    if record["record_sha256"] != expected:
        print("FAIL")
        print(f"the record file was modified after export: record_sha256 is {record['record_sha256']}, recomputed {expected}")
        return EXIT_FAIL
    leaf_digests = [str(leaf["digest"]) for leaf in record["leaves"]]
    recomputed = merkle_root(leaf_digests)
    if record["merkle_root"] != recomputed:
        print("FAIL")
        print(f"the record is internally inconsistent: merkle_root is {record['merkle_root']}, its leaves hash to {recomputed}")
        return EXIT_FAIL

    # Then the day in the current database against the published record.
    published = {int(leaf["sequence"]): str(leaf["digest"]) for leaf in record["leaves"]}
    current = {anchor.sequence: leaf_digest(anchor) for anchor in load_day_anchors(day)}
    missing = sorted(set(published) - set(current))
    extra = sorted(set(current) - set(published))
    changed = sorted(sequence for sequence in set(published) & set(current) if published[sequence] != current[sequence])
    if missing or extra or changed:
        print("FAIL")
        if changed:
            first = changed[0]
            print(
                f"changed anchor at sequence {first}: record leaf digest {published[first]}, current leaf digest {current[first]}"
                + (f" ({len(changed) - 1} more changed)" if len(changed) > 1 else "")
            )
        if missing:
            first = missing[0]
            print(
                f"missing anchor at sequence {first}: record leaf digest {published[first]} is not in the database for that day"
                + (f" ({len(missing) - 1} more missing)" if len(missing) > 1 else "")
            )
        if extra:
            first = extra[0]
            print(
                f"extra anchor at sequence {first}: current leaf digest {current[first]} is not in the published record"
                + (f" ({len(extra) - 1} more extra)" if len(extra) > 1 else "")
            )
        print(f"record root {record['merkle_root']}")
        print(f"current root {merkle_root([current[s] for s in sorted(current)])}")
        return EXIT_FAIL

    range_text = f"sequences {record['start_sequence']}-{record['end_sequence']}" if record["count"] else "no anchors"
    print("PASS")
    print(
        f"date {day}: {record['count']} anchors ({range_text}), merkle root {record['merkle_root']}, the current chain matches the witness record"
    )
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="anchor_witness.py",
        description="Daily external anchor witness for the Q-Netra audit chain. See docs/ANCHOR_WITNESS.md for the design, the exact hashed bytes and the operator schedule.",
        epilog=EXIT_CODES_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    export = sub.add_parser("export", help="write one day's witness record (JSON)")
    export.add_argument("--date", required=True, help="the UTC day to witness, YYYY-MM-DD (not a future day)")
    destination = export.add_mutually_exclusive_group(required=True)
    destination.add_argument("--out", help="write the record to this path (UTF-8, LF line endings)")
    destination.add_argument("--stdout", action="store_true", help="write the record to stdout instead of a file")
    export.set_defaults(func=cmd_export)

    verify = sub.add_parser("verify", help="recompute a day from the database and compare it with a record")
    verify.add_argument("--record", required=True, help="path of the exported witness record")
    verify.add_argument("--date", help="the UTC day to verify, YYYY-MM-DD; defaults to the record's day and must agree with it")
    verify.set_defaults(func=cmd_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as exc:  # cron needs one clear line, not a traceback
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
