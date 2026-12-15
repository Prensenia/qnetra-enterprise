"""The audit digest must cover every stored field, keyed and chained.

The writer stores `audit_hmac`, so the verifier recomputes the same keyed value.
These run without a database: `app.audit` has no imports that touch one.
"""

from app.audit import GENESIS, audit_digest, audit_hmac, chain_order, verify_chain

KEY = "chain-test-key"


def _entry(**overrides):
    entry = {
        "id": "a1",
        "case_id": "CYB-2026-089",
        "user_email": "admin@cybernautics.in",
        "role": "Lead Investigator",
        "client_ip": "10.0.0.5",
        "action": "EXPORT_PDF",
        "details": "sha256=abc",
        "timestamp_utc": "2026-12-10T10:00:00Z",
        "prev_hash": GENESIS,
        "digest_scheme": "hmac",
    }
    entry.update(overrides)
    entry["payload_sha256"] = audit_hmac(entry, KEY)
    return entry


def _legacy(**overrides):
    """A row from before the key existed: its stored digest is a plain SHA-256."""
    entry = {
        "id": "old",
        "case_id": "CYB-2026-089",
        "user_email": "admin@cybernautics.in",
        "role": "Lead Investigator",
        "client_ip": "10.0.0.5",
        "action": "READ_CASE_GRAPH",
        "details": "graph opened",
        "timestamp_utc": "2026-12-09T10:00:00Z",
        "prev_hash": GENESIS,
        "digest_scheme": "sha256",
    }
    entry.update(overrides)
    entry["payload_sha256"] = audit_digest(entry)
    return entry


def test_digest_is_stable():
    assert audit_hmac(_entry(), KEY) == audit_hmac(_entry(), KEY)


def test_digest_covers_every_identity_field():
    base = audit_hmac(_entry(), KEY)
    for field in ("id", "role", "client_ip", "timestamp_utc", "action", "details", "user_email", "case_id"):
        tampered = _entry(**{field: "changed"})
        assert tampered["payload_sha256"] != base, field


def test_a_row_written_the_way_the_writer_writes_it_verifies():
    # The regression this pins: a genuine row compared against an unkeyed digest.
    assert verify_chain([_entry()], KEY) == (True, None, 0)


def test_rewriting_the_time_breaks_the_chain():
    entry = _entry()
    entry["timestamp_utc"] = "2026-12-10T09:59:59Z"
    assert verify_chain([entry], KEY) == (False, 0, 0)


def test_rewriting_the_role_breaks_the_chain():
    # Built as a valid Lead Investigator entry, then edited in place — the classic
    # "change the actor after the fact" edit. The stored digest no longer matches.
    entry = _entry()
    entry["role"] = "Auditor"
    assert verify_chain([entry], KEY) == (False, 0, 0)


def test_two_linked_entries_verify():
    first = _entry()
    second = _entry(id="a2", prev_hash=first["payload_sha256"])
    assert verify_chain([first, second], KEY) == (True, None, 0)


def test_reordering_breaks_the_chain():
    first = _entry()
    second = _entry(id="a2", prev_hash=first["payload_sha256"])
    assert verify_chain([second, first], KEY)[0] is False


def test_deleting_a_middle_entry_is_detected():
    first = _entry()
    second = _entry(id="a2", prev_hash=first["payload_sha256"])
    third = _entry(id="a3", prev_hash=second["payload_sha256"])
    assert verify_chain([first, third], KEY) == (False, 1, 0)


def test_a_forged_chain_with_an_unkeyed_digest_does_not_verify():
    # An attacker who edits the table can recompute a plain SHA-256; only the
    # keyed value makes that useless.
    entry = _entry()
    entry["details"] = "rewritten"
    entry["payload_sha256"] = audit_hmac(entry, "guessed-key")
    assert verify_chain([entry], KEY) == (False, 0, 0)


def test_without_a_key_nothing_is_verified():
    assert verify_chain([_entry()], "")[0] is False


def test_a_legacy_row_is_counted_and_not_presented_as_key_verified():
    old = _legacy()
    first = _entry(prev_hash=old["payload_sha256"])
    assert verify_chain([old, first], KEY) == (True, None, 1)
    # Removing the marker would make the keyed era start at a row whose link does
    # not point at GENESIS, so the row is still checked, not skipped.
    old["digest_scheme"] = "hmac"
    old["payload_sha256"] = audit_hmac(old, KEY)
    first["prev_hash"] = old["payload_sha256"]
    first["payload_sha256"] = audit_hmac(first, KEY)
    assert verify_chain([old, first], KEY) == (True, None, 0)


def test_chain_order_follows_the_links_not_the_clock():
    # Two writes can share a timestamp; the links, not the sort key, say the order.
    first = _entry(id="b1", timestamp_utc="2026-12-10T10:00:00Z")
    second = _entry(id="b2", timestamp_utc="2026-12-10T10:00:00Z", prev_hash=first["payload_sha256"])
    assert [row["id"] for row in chain_order([second, first])] == ["b1", "b2"]


def test_a_tampered_legacy_row_is_detected():
    old = _legacy()
    old["details"] = "rewritten after the fact"
    assert verify_chain([old], KEY) == (False, 0, 0)
