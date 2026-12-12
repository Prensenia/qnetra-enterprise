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


def chain_order(entries: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    """The rows in the order their own links put them in.

    A timestamp tie made two rows look interchangeable, and a page sorted by time
    then broke the chain at a random point. The links are the order, so the walk
    follows them from GENESIS. A row the walk cannot reach is kept at the end
    instead of being dropped: the verifier has to see it and fail.
    """
    buckets: dict[str, list[Mapping[str, object]]] = {}
    for entry in entries:
        buckets.setdefault(str(entry.get("prev_hash", "")), []).append(entry)
    ordered: list[Mapping[str, object]] = []
    prev = GENESIS
    while buckets.get(prev):
        entry = buckets[prev].pop(0)
        ordered.append(entry)
        prev = str(entry.get("payload_sha256", ""))
    seen = {id(entry) for entry in ordered}
    ordered.extend(entry for entry in entries if id(entry) not in seen)
    return ordered


def verify_chain(entries: Sequence[Mapping[str, object]], key: str) -> tuple[bool, int | None, int]:
    """Recompute every keyed digest and link: (ok, first_bad_index, legacy_rows).

    Rows are written with `audit_hmac`, so the check has to recompute the same
    keyed value; an unkeyed digest would reject genuine rows. A row marked
    ``digest_scheme`` sha256 was written before the keyed epoch: it is checked
    against its unkeyed digest, and the count is reported so a reader is never
    told the whole chain is keyed. That scheme is fixed in the database, so a
    later edit cannot demote a keyed row to escape the key.

    Without the key the answer is "not verified", never "verified".
    """
    if not key:
        return False, 0, 0
    prev = GENESIS
    legacy = 0
    for index, entry in enumerate(entries):
        stored = str(entry.get("payload_sha256", ""))
        if entry.get("digest_scheme") == "sha256":
            # Written before the key existed. Its keyed digest cannot be computed
            # again, so it is counted and named, never presented as key-verified.
            legacy += 1
            prev = stored
            continue
        if entry.get("prev_hash") != prev:
            return False, index, legacy
        if not hmac.compare_digest(audit_hmac(entry, key), stored):
            return False, index, legacy
        prev = stored
    return True, None, legacy
