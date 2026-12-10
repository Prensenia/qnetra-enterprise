"""Tamper-evident audit digest.

Kept free of database imports so it can be imported (and tested) without a live
Postgres. The digest covers every field that is stored, so an edit to the actor,
the role, the source IP or the time of an action breaks the chain.
"""

import hashlib

GENESIS = "0" * 64


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def audit_link(entry: dict) -> str:
    """The exact string that is hashed for one audit entry."""
    return "|".join(
        str(entry.get(key, ""))
        for key in (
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
    )


def audit_digest(entry: dict) -> str:
    return sha256(audit_link(entry))


def verify_chain(entries: list) -> tuple[bool, int | None]:
    """Recompute every digest and link. Returns (ok, first_bad_index)."""
    prev = GENESIS
    for index, entry in enumerate(entries):
        if entry.get("prev_hash") != prev:
            return False, index
        if audit_digest(entry) != entry.get("payload_sha256"):
            return False, index
        prev = entry["payload_sha256"]
    return True, None
