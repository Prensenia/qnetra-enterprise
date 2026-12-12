"""Tamper-evident audit digest.

Kept free of database imports so it can be imported (and tested) without a live
Postgres. The digest covers every field that is stored, so an edit to the actor,
the role, the source IP or the time of an action breaks the chain.
"""

import hashlib
import hmac
import json
from typing import Mapping, Sequence, TypedDict

GENESIS = "0" * 64

_FIELDS = (
    "prev_hash",
    "id",
    "case_id",
    "user_email",
    "role",
    "client_ip",
    "timestamp_utc",
    "action",
    "details",
)


class AuditEntry(TypedDict):
    """One stored row. The digest reads every key below."""

    id: str
    case_id: str
    user_email: str
    role: str
    client_ip: str
    action: str
    details: str
    timestamp_utc: str
    prev_hash: str
    payload_sha256: str


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def audit_link(entry: Mapping[str, object]) -> str:
    """The exact string that is hashed for one audit entry."""
    return "|".join(str(entry.get(key, "")) for key in _FIELDS)


def audit_digest(entry: Mapping[str, object]) -> str:
    return sha256(audit_link(entry))


def canonical_row(entry: Mapping[str, object]) -> str:
    """Canonical JSON of the hashed fields: same bytes on every machine."""
    return json.dumps({key: str(entry.get(key, "")) for key in _FIELDS}, sort_keys=True, separators=(",", ":"))


def audit_hmac(entry: Mapping[str, object], key: str) -> str:
    """HMAC-SHA256(key, previous_hmac + canonical_row), as locked in D9."""
    message = str(entry.get("prev_hash", "")) + canonical_row(entry)
    return hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()


def verify_chain(entries: Sequence[Mapping[str, object]]) -> tuple[bool, int | None]:
    """Recompute every digest and link. Returns (ok, first_bad_index)."""
    prev = GENESIS
    for index, entry in enumerate(entries):
        if entry.get("prev_hash") != prev:
            return False, index
        if audit_digest(entry) != entry.get("payload_sha256"):
            return False, index
        prev = str(entry.get("payload_sha256", ""))
    return True, None
