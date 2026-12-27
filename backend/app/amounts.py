"""One amount unit per stored value: a number with its asset and decimals."""

from __future__ import annotations

from typing import Any

# Decimal places for the assets the intake knows today. An unknown asset gets None
# rather than a guessed precision.
ASSET_DECIMALS: dict[str, int] = {"INR": 2, "USDT": 6}


def asset_decimals(asset: str) -> int | None:
    """Decimal places for a known asset, or None when the asset is unknown."""
    return ASSET_DECIMALS.get(str(asset or "").strip().upper())


def node_amount(amount: float | None, asset: str | None) -> dict[str, Any]:
    """The three stored node fields for one amount: amount, asset, decimals."""
    if amount is None or not asset:
        return {"amount": None, "asset": None, "decimals": None}
    return {"amount": amount, "asset": str(asset), "decimals": asset_decimals(str(asset))}


def add_case_total(case: dict[str, Any], asset: str, amount: float | None) -> None:
    """Add one amount to the case totals under its own asset and decimals."""
    if amount is None:
        return
    key = str(asset)
    totals = case.setdefault("totals", {})
    entry = totals.setdefault(key, {"amount": 0.0, "decimals": asset_decimals(key)})
    entry["amount"] = float(entry.get("amount") or 0.0) + float(amount)
