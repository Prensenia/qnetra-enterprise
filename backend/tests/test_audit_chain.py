"""The audit digest must cover every stored field.

These run without a database: `app.audit` has no imports that touch one.
"""

from app.audit import GENESIS, audit_digest, verify_chain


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
    }
    entry.update(overrides)
    entry["payload_sha256"] = audit_digest(entry)
    return entry


def test_digest_is_stable():
    assert audit_digest(_entry()) == audit_digest(_entry())


def test_digest_covers_every_identity_field():
    base = audit_digest(_entry())
    for field in ("id", "role", "client_ip", "timestamp_utc", "action", "details", "user_email", "case_id"):
        tampered = _entry(**{field: "changed"})
        assert tampered["payload_sha256"] != base, field


def test_rewriting_the_time_breaks_the_chain():
    entry = _entry()
    entry["timestamp_utc"] = "2026-12-10T09:59:59Z"
    ok, index = verify_chain([entry])
    assert ok is False
    assert index == 0


def test_rewriting_the_role_breaks_the_chain():
    # Built as a valid Lead Investigator entry, then edited in place — the classic
    # "change the actor after the fact" edit. The stored digest no longer matches.
    entry = _entry()
    entry["role"] = "Auditor"
    ok, index = verify_chain([entry])
    assert ok is False
    assert index == 0


def test_two_linked_entries_verify():
    first = _entry()
    second = _entry(id="a2", prev_hash=first["payload_sha256"])
    ok, index = verify_chain([first, second])
    assert (ok, index) == (True, None)


def test_reordering_breaks_the_chain():
    first = _entry()
    second = _entry(id="a2", prev_hash=first["payload_sha256"])
    ok, index = verify_chain([second, first])
    assert ok is False
    assert index == 0


def test_deleting_a_middle_entry_is_detected():
    first = _entry()
    second = _entry(id="a2", prev_hash=first["payload_sha256"])
    third = _entry(id="a3", prev_hash=second["payload_sha256"])
    ok, index = verify_chain([first, third])
    assert ok is False
    assert index == 1
