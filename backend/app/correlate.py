"""Deterministic fiat-to-crypto (P2P) correlation.

Engine version: ``p2p-corr-1.0.0``.

The function takes bank statement rows and on-chain transfer rows supplied by
the caller (it never fetches anything itself) and returns candidate pairs with a
score, the reasons for the score and a confidence band. Every result is a
hypothesis, not a finding: the bank debit and the on-chain transfer are two
separate records, and matching on time, amount and address reuse cannot prove
that the money is the same money or who owns either account.

Scoring, fixed so the same inputs always give the same output:

    time window (UTC gap, chain minus bank)   <=30 min 40 | <=2 h 30 | <=6 h 15 | <=24 h 5
    amount match (needs rate + source + date) <=1% 35 | <=3% 25 | <=5% 15 | <=10% 5
    exchange deposit tag present              15
    deposit address reused in the inputs      10

Pairs outside the window (-5 min clock grace to ``max_window_seconds``) or
outside the 10% amount tolerance (when a rate is available) are rejected, not
scored. Confidence is a band on the score, never a probability: >=70 high,
>=45 medium, else low. High is still a hypothesis.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

ENGINE_VERSION = "p2p-corr-1.0.0"
DISCLAIMER = "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023."
DEFAULT_WINDOW_SECONDS = 24 * 60 * 60
CLOCK_GRACE_SECONDS = 5 * 60
MAX_AMOUNT_DIFF = 0.10

WEIGHTS = {
    "time_window": 40,
    "amount_match": 35,
    "exchange_deposit_tag": 15,
    "address_reuse": 10,
}
CONFIDENCE_BANDS = {"high": 70, "medium": 45}

DOES_NOT_PROVE = [
    "That the bank debit and the on-chain transfer are the same funds; this is a correlation, not a transfer of title.",
    "Who owns the bank account or the wallet; ownership needs exchange KYC or bank records obtained under BNSS s.94.",
    "That the exchange deposit address is a personal wallet; a hot wallet pools many customers.",
    "That the wallet or account is linked to the accused or to the predicate offence.",
    "That address reuse means common ownership; exchanges reuse deposit addresses for many users.",
]


def _parse_utc(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp as UTC; a value without a zone is read as UTC."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _to_float(value: Any) -> float | None:
    """Return a finite positive number, or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")) or number <= 0:
        return None
    return number


def _time_points(gap_seconds: float) -> int:
    """Score how close the two records are in time."""
    if gap_seconds <= 30 * 60:
        return WEIGHTS["time_window"]
    if gap_seconds <= 2 * 60 * 60:
        return 30
    if gap_seconds <= 6 * 60 * 60:
        return 15
    return 5


def _amount_points(diff_ratio: float) -> int:
    """Score the closeness of the fiat and converted-token amounts."""
    if diff_ratio <= 0.01:
        return WEIGHTS["amount_match"]
    if diff_ratio <= 0.03:
        return 25
    if diff_ratio <= 0.05:
        return 15
    return 5


def _confidence(score: int) -> str:
    """Map a score to a label; the label is never a probability."""
    if score >= CONFIDENCE_BANDS["high"]:
        return "high"
    if score >= CONFIDENCE_BANDS["medium"]:
        return "medium"
    return "low"


def _rate_meta(rate: Any, source: Any, date: Any) -> tuple[float | None, str]:
    """Use a rate only when value, source and date are all present."""
    value = _to_float(rate)
    source_text = str(source or "").strip()
    date_text = str(date or "").strip()
    if rate is None:
        return None, "rate_not_supplied"
    if value is None:
        return None, "rate_invalid"
    if not source_text or not date_text:
        return None, "rate_missing_source_or_date"
    return value, ""


def correlate(
    bank_rows: Sequence[Mapping[str, Any]],
    chain_transfers: Sequence[Mapping[str, Any]],
    *,
    usdt_inr_rate: Any = None,
    rate_source: Any = "",
    rate_date: Any = "",
    max_window_seconds: int = DEFAULT_WINDOW_SECONDS,
) -> dict[str, Any]:
    """Return scored candidate pairs between bank debits and on-chain transfers.

    The input rows are plain mappings so a CSV parse or an API body can both be
    passed in. Bad rows are skipped with a reason instead of raising.
    """
    rate, rate_reason = _rate_meta(usdt_inr_rate, rate_source, rate_date)
    skipped: list[dict[str, Any]] = []

    banks: list[dict[str, Any]] = []
    for index, row in enumerate(bank_rows):
        direction = str(row.get("direction") or "debit").strip().lower()
        if direction in {"credit", "cr"}:
            skipped.append({"side": "bank", "index": index, "reason": "not a debit"})
            continue
        amount = _to_float(row.get("amount"))
        when = _parse_utc(row.get("timestamp"))
        if amount is None:
            skipped.append({"side": "bank", "index": index, "reason": "amount must be a positive number"})
            continue
        if when is None:
            skipped.append({"side": "bank", "index": index, "reason": "timestamp is not ISO-8601"})
            continue
        banks.append({"index": index, "row": dict(row), "amount": amount, "when": when})

    transfers: list[dict[str, Any]] = []
    for index, row in enumerate(chain_transfers):
        amount = _to_float(row.get("amount"))
        when = _parse_utc(row.get("timestamp"))
        tx_hash = str(row.get("tx_hash") or "").strip()
        to_address = str(row.get("to") or row.get("to_address") or "").strip()
        from_address = str(row.get("from") or row.get("from_address") or "").strip()
        if amount is None:
            skipped.append({"side": "chain", "index": index, "reason": "amount must be a positive number"})
            continue
        if when is None:
            skipped.append({"side": "chain", "index": index, "reason": "timestamp is not ISO-8601"})
            continue
        if not tx_hash or not to_address or not from_address:
            skipped.append({"side": "chain", "index": index, "reason": "tx_hash, from and to are required"})
            continue
        transfers.append(
            {
                "index": index,
                "row": dict(row),
                "amount": amount,
                "when": when,
                "tx_hash": tx_hash,
                "to": to_address,
            }
        )

    deposit_counts = Counter(item["to"] for item in transfers)
    candidates: list[dict[str, Any]] = []

    for bank in banks:
        for transfer in transfers:
            gap = (transfer["when"] - bank["when"]).total_seconds()
            if gap < -CLOCK_GRACE_SECONDS or gap > max_window_seconds:
                continue

            reasons: list[dict[str, Any]] = []
            time_pts = _time_points(max(gap, 0.0))
            reasons.append(
                {
                    "code": "time_window",
                    "points": time_pts,
                    "detail": f"chain transfer is {int(gap)}s after the bank debit (window {max_window_seconds}s)",
                }
            )
            score = time_pts
            diff_pct: float | None = None

            if rate is None:
                reasons.append(
                    {
                        "code": "amount_not_computed",
                        "points": 0,
                        "detail": f"no USDT-INR rate with source and date ({rate_reason}); amount match not scored",
                    }
                )
            else:
                expected_inr = transfer["amount"] * rate
                diff_ratio = abs(expected_inr - bank["amount"]) / bank["amount"]
                if diff_ratio > MAX_AMOUNT_DIFF:
                    continue
                diff_pct = round(diff_ratio * 100, 3)
                amount_pts = _amount_points(diff_ratio)
                score += amount_pts
                reasons.append(
                    {
                        "code": "amount_match",
                        "points": amount_pts,
                        "detail": f"USDT converted at {rate} INR gives {expected_inr:.2f} INR, {diff_pct}% from the debit",
                    }
                )

            row = transfer["row"]
            exchange_tag = str(row.get("deposit_tag") or row.get("exchange") or "").strip()
            if exchange_tag:
                score += WEIGHTS["exchange_deposit_tag"]
                reasons.append(
                    {
                        "code": "exchange_deposit_tag",
                        "points": WEIGHTS["exchange_deposit_tag"],
                        "detail": f"address is tagged as an exchange deposit address: {exchange_tag}",
                    }
                )

            reuse = deposit_counts[transfer["to"]]
            if reuse > 1:
                score += WEIGHTS["address_reuse"]
                reasons.append(
                    {
                        "code": "address_reuse",
                        "points": WEIGHTS["address_reuse"],
                        "detail": f"address appears {reuse} times as a recipient in the supplied transfers",
                    }
                )

            score = min(100, score)
            candidates.append(
                {
                    "hypothesis": True,
                    "status": "hypothesis_not_proof",
                    "score": score,
                    "confidence": _confidence(score),
                    "reasons": reasons,
                    "time_gap_seconds": int(gap),
                    "amount_difference_pct": diff_pct,
                    "bank_row": bank["row"],
                    "bank_index": bank["index"],
                    "chain_transfer": transfer["row"],
                    "chain_index": transfer["index"],
                    "exchange_deposit_tag": exchange_tag,
                    "deposit_address_reused": reuse > 1,
                    "engine_version": ENGINE_VERSION,
                    "legal_disclaimer": DISCLAIMER,
                    "does_not_prove": list(DOES_NOT_PROVE),
                }
            )

    candidates.sort(
        key=lambda item: (
            -item["score"],
            str(item["chain_transfer"].get("timestamp") or ""),
            str(item["chain_transfer"].get("tx_hash") or ""),
            item["bank_index"],
        )
    )

    return {
        "engine_version": ENGINE_VERSION,
        "ai_used": False,
        "hypothesis_only": True,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "skipped": skipped,
        "inputs": {"bank_rows": len(bank_rows), "chain_transfers": len(chain_transfers)},
        "rate": (
            {"value": rate, "source": str(rate_source), "date": str(rate_date)}
            if rate is not None
            else {"value": None, "reason": rate_reason}
        ),
        "thresholds": {
            "max_window_seconds": max_window_seconds,
            "clock_grace_seconds": CLOCK_GRACE_SECONDS,
            "max_amount_difference_pct": MAX_AMOUNT_DIFF * 100,
            "weights": dict(WEIGHTS),
            "confidence_bands": dict(CONFIDENCE_BANDS),
        },
        "legal_disclaimer": DISCLAIMER,
        "does_not_prove": list(DOES_NOT_PROVE),
    }
