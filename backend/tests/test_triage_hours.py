"""P09-F01: dashboard triage median groups the ledger once by case."""


def test_triage_hours_groups_the_ledger_once():
    from app.routers.dashboard import _triage_hours

    cases = [{"case_id": "A"}, {"case_id": "B"}]
    ledger = [
        {"case_id": "A", "action": "CASE_SUBMITTED", "timestamp_utc": "2026-01-01T00:00:00Z"},
        {"case_id": "A", "action": "ANALYZE", "timestamp_utc": "2026-01-01T02:00:00Z"},
        {"case_id": "B", "action": "CASE_SUBMITTED", "timestamp_utc": "2026-01-01T00:00:00Z"},
        {"case_id": "B", "action": "GENERATE_NOTICE", "timestamp_utc": "2026-01-01T04:00:00Z"},
    ]
    assert _triage_hours(cases, ledger) == 3.0
