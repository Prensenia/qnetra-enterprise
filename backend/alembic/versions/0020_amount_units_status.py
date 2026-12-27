"""Alembic revision: one amount unit per stored value and stored transfer status.

Rewrites the case JSON documents so node amounts carry amount, asset and decimals,
edges carry decimals and a status field, and case totals are kept per asset with
their decimals. No asset-specific field names remain.
"""

import json

from alembic import op
import sqlalchemy as sa

revision = "0020_amount_units_status"
down_revision = "0019_cashout_trail"
branch_labels = None
depends_on = None

_DECIMALS = {"INR": 2, "USDT": 6}


def _upgrade_document(raw: str) -> str:
    """Rewrite one stored case document to the amount and status model."""
    case = json.loads(raw)
    for node in case.get("nodes") or []:
        if "amount_inr" in node or "amount_usdt" in node:
            inr = node.pop("amount_inr", None)
            usdt = node.pop("amount_usdt", None)
            if inr is not None:
                node["amount"], node["asset"], node["decimals"] = inr, "INR", 2
            elif usdt is not None:
                node["amount"], node["asset"], node["decimals"] = usdt, "USDT", 6
            else:
                node.setdefault("amount", None)
                node.setdefault("asset", None)
                node.setdefault("decimals", None)
    for edge in case.get("edges") or []:
        asset = str(edge.get("asset") or "").upper()
        edge.setdefault("decimals", _DECIMALS.get(asset))
        edge.setdefault("status", None)
    if "total_inr" in case or "total_usdt" in case:
        totals = case.setdefault("totals", {})
        inr = case.pop("total_inr", None)
        usdt = case.pop("total_usdt", None)
        if inr is not None:
            totals.setdefault("INR", {"amount": float(inr), "decimals": 2})
        if usdt is not None:
            totals.setdefault("USDT", {"amount": float(usdt), "decimals": 6})
    return json.dumps(case)


def _downgrade_document(raw: str) -> str:
    """Rewrite one case document back to the old amount field names."""
    case = json.loads(raw)
    for node in case.get("nodes") or []:
        amount = node.pop("amount", None)
        asset = node.pop("asset", None)
        node.pop("decimals", None)
        node["amount_inr"] = amount if str(asset or "").upper() == "INR" else None
        node["amount_usdt"] = amount if asset and str(asset).upper() != "INR" else None
    for edge in case.get("edges") or []:
        edge.pop("decimals", None)
        edge.pop("status", None)
    totals = case.pop("totals", None)
    if isinstance(totals, dict):
        case["total_inr"] = (totals.get("INR") or {}).get("amount")
        case["total_usdt"] = (totals.get("USDT") or {}).get("amount")
    return json.dumps(case)


def upgrade() -> None:
    """Apply the document rewrite to every stored case."""
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT case_id, data FROM cases")).fetchall()
    for case_id, data in rows:
        bind.execute(
            sa.text("UPDATE cases SET data = :data WHERE case_id = :case_id"),
            {"data": _upgrade_document(data), "case_id": case_id},
        )


def downgrade() -> None:
    """Restore the old amount field names on every stored case."""
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT case_id, data FROM cases")).fetchall()
    for case_id, data in rows:
        bind.execute(
            sa.text("UPDATE cases SET data = :data WHERE case_id = :case_id"),
            {"data": _downgrade_document(data), "case_id": case_id},
        )
