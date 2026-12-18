"""The P2P correlation engine is deterministic and never calls a match proof."""

import copy

from app.correlate import DISCLAIMER, DOES_NOT_PROVE, ENGINE_VERSION, correlate


def _bank(amount=470000, timestamp="2026-09-08T10:31:04Z", direction="debit", utr="420192830192"):
    return {"timestamp": timestamp, "amount": amount, "utr": utr, "counterparty": "WazirX", "direction": direction}


def _chain(amount=5200.0, timestamp="2026-09-08T10:34:23Z", tx_hash="0xabc", to="0xdeposit", exchange="WazirX"):
    return {
        "tx_hash": tx_hash,
        "timestamp": timestamp,
        "from": "0xhot",
        "to": to,
        "amount": amount,
        "token": "USDT",
        "chain": "ethereum",
        "exchange": exchange,
    }


RATE = {"usdt_inr_rate": 90.3846, "rate_source": "exchange daily average", "rate_date": "2026-09-08"}


def test_strong_match_is_high_confidence_and_still_a_hypothesis():
    result = correlate([_bank()], [_chain()], **RATE)
    assert result["ai_used"] is False
    assert result["candidate_count"] == 1
    match = result["candidates"][0]
    assert match["hypothesis"] is True
    assert match["status"] == "hypothesis_not_proof"
    assert match["confidence"] == "high"
    assert match["score"] == 90  # 40 time + 35 amount + 15 exchange tag
    assert match["engine_version"] == ENGINE_VERSION
    assert match["legal_disclaimer"] == DISCLAIMER
    assert match["does_not_prove"] == DOES_NOT_PROVE
    codes = [reason["code"] for reason in match["reasons"]]
    assert codes == ["time_window", "amount_match", "exchange_deposit_tag"]


def test_without_a_rate_the_amount_is_not_scored_or_guessed():
    result = correlate([_bank()], [_chain(exchange="")])
    assert result["rate"]["value"] is None
    assert result["rate"]["reason"] == "rate_not_supplied"
    match = result["candidates"][0]
    assert match["amount_difference_pct"] is None
    assert match["score"] == 40
    assert match["confidence"] == "low"
    assert any(reason["code"] == "amount_not_computed" for reason in match["reasons"])


def test_a_rate_without_source_or_date_is_ignored():
    result = correlate([_bank()], [_chain(exchange="")], usdt_inr_rate=90.0, rate_source="", rate_date="")
    assert result["rate"]["reason"] == "rate_missing_source_or_date"
    assert result["candidates"][0]["amount_difference_pct"] is None


def test_a_transfer_outside_the_window_is_not_a_candidate():
    late = _chain(timestamp="2026-09-10T10:34:23Z")
    result = correlate([_bank()], [late], **RATE)
    assert result["candidates"] == []
    early = _chain(timestamp="2026-09-08T10:20:00Z")  # more than the 5 min grace before the debit
    assert correlate([_bank()], [early], **RATE)["candidates"] == []


def test_amount_outside_ten_percent_is_rejected_when_a_rate_exists():
    wrong = _chain(amount=1000)
    result = correlate([_bank()], [wrong], **RATE)
    assert result["candidates"] == []


def test_a_mid_band_match_is_medium_not_high():
    # 1.5 hours gap (30 points) and 4% amount difference (15 points), no tags.
    chain = _chain(amount=5200 * 1.04, timestamp="2026-09-08T12:01:00Z", exchange="")
    result = correlate([_bank()], [chain], **RATE)
    match = result["candidates"][0]
    assert match["score"] == 45
    assert match["confidence"] == "medium"
    assert match["hypothesis"] is True


def test_address_reuse_adds_the_weak_signal_and_says_so():
    one = _chain(exchange="")
    two = _chain(timestamp="2026-09-08T11:00:00Z", tx_hash="0xdef", amount=1000, exchange="")
    result = correlate([_bank()], [one, two], **RATE)
    assert result["candidate_count"] == 1  # only the similar-amount transfer survives
    match = result["candidates"][0]
    assert match["deposit_address_reused"] is True
    # 40 time + 35 amount + 10 reuse; the second transfer is rejected on amount.
    assert match["score"] == 85


def test_a_credit_row_is_skipped_not_matched():
    result = correlate([_bank(direction="credit")], [_chain()], **RATE)
    assert result["candidates"] == []
    assert result["skipped"] == [{"side": "bank", "index": 0, "reason": "not a debit"}]


def test_invalid_rows_are_skipped_with_a_reason():
    result = correlate(
        [{"timestamp": "not-a-date", "amount": 100}, {"timestamp": "2026-09-08T10:00:00Z", "amount": -5}],
        [{"tx_hash": "", "timestamp": "2026-09-08T10:00:00Z", "from": "a", "to": "b", "amount": 1}],
        **RATE,
    )
    assert result["candidates"] == []
    assert len(result["skipped"]) == 3
    assert all(item["reason"] for item in result["skipped"])


def test_output_is_deterministic_and_ordered_by_score():
    banks = [
        _bank(timestamp="2026-09-08T10:31:04Z", utr="A"),
        _bank(timestamp="2026-09-08T10:20:00Z", utr="B"),
    ]
    chains = [
        _chain(timestamp="2026-09-08T10:34:23Z", tx_hash="0x1"),
        _chain(timestamp="2026-09-08T12:00:00Z", tx_hash="0x2"),
    ]
    first = correlate(copy.deepcopy(banks), copy.deepcopy(chains), **RATE)
    second = correlate(copy.deepcopy(banks), copy.deepcopy(chains), **RATE)
    assert first == second
    scores = [item["score"] for item in first["candidates"]]
    assert scores == sorted(scores, reverse=True)
    assert first["candidate_count"] == 4
