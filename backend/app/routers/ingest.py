import hashlib
import io
import json

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from ..auth import machine_or_staff
from ..config import MAX_UPLOAD_MB
from ..net import client_ip as resolve_client_ip
from ..store import CASES, add_audit, locked_case, save_case

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])

# A case is a bounded record, not a log sink: a key holder must not be able to
# grow one document without limit.
MAX_NODES_PER_CASE = 2000
MAX_EDGES_PER_CASE = 5000
MAX_ID_LEN = 200


class IngestResult(BaseModel):
    status: str
    filename: str
    sha256: str
    rows: int


class WebhookResult(BaseModel):
    status: str
    received: bool


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _add_edge(case, edge) -> bool:
    """Append only if this exact edge is not already on the case."""
    if any(e["id"] == edge["id"] for e in case["edges"]):
        return False
    case["edges"].append(edge)
    return True


def _client_ip(request: Request) -> str:
    return resolve_client_ip(request)


def _check_capacity(case) -> None:
    if len(case["nodes"]) > MAX_NODES_PER_CASE or len(case["edges"]) > MAX_EDGES_PER_CASE:
        raise HTTPException(status_code=413, detail="Case graph limit reached")


@router.post("/batch", response_model=IngestResult)
async def ingest_batch(
    request: Request,
    file: UploadFile = File(...),
    case_id: str = Form(...),
    client_sha256: str = Form(None),
    user=Depends(machine_or_staff),
):
    content = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_UPLOAD_MB} MB")
    file_hash = hashlib.sha256(content).hexdigest()
    if client_sha256 and client_sha256 != file_hash:
        raise HTTPException(status_code=400, detail="TAMPER_DETECTED")
    if case_id not in CASES:
        raise HTTPException(status_code=404, detail="Case not found")

    try:
        if (file.filename or "").lower().endswith(".xlsx"):
            df = pd.read_excel(io.BytesIO(content))
        else:
            df = pd.read_csv(io.BytesIO(content))
    except Exception:
        raise HTTPException(status_code=400, detail="Could not parse the file as CSV or XLSX")

    rows_added = 0
    added_inr = 0.0
    with locked_case(case_id) as case:
        # Idempotency: the same file bytes can never be applied twice to one case.
        seen = case.setdefault("ingest_hashes", [])
        if file_hash in seen:
            add_audit(
                case_id,
                user["email"],
                user["role"],
                "INGEST_DUPLICATE",
                f"{file.filename} sha256={file_hash}",
                client_ip=_client_ip(request),
            )
            return IngestResult(
                status="duplicate",
                filename=file.filename or "",
                sha256=file_hash,
                rows=0,
            )

        for _, r in df.iterrows():
            src = str(r.get("source_id", r.get("source", "")))[:MAX_ID_LEN]
            stype = str(r.get("source_type", "BankAccount"))[:60]
            tgt = str(r.get("target_id", r.get("target", "")))[:MAX_ID_LEN]
            ttype = str(r.get("target_type", "UPI"))[:60]
            try:
                amt = float(str(r.get("amount", 0) or 0))
            except (TypeError, ValueError):
                continue
            asset = str(r.get("asset", "INR"))[:20]
            ts = str(r.get("timestamp", ""))[:40]
            if not src or not tgt or src == "nan" or tgt == "nan":
                continue
            if not any(n["id"] == src for n in case["nodes"]):
                case["nodes"].append(
                    {
                        "id": src,
                        "type": stype,
                        "label": src,
                        "risk_score": 50,
                        "risk_tier": "ELEVATED",
                        "amount_inr": amt if asset == "INR" else None,
                        "amount_usdt": amt if asset != "INR" else None,
                        "timestamp": ts,
                        "metadata": {},
                    }
                )
            if not any(n["id"] == tgt for n in case["nodes"]):
                case["nodes"].append(
                    {
                        "id": tgt,
                        "type": ttype,
                        "label": tgt,
                        "risk_score": 50,
                        "risk_tier": "ELEVATED",
                        "amount_inr": None,
                        "amount_usdt": None,
                        "timestamp": ts,
                        "metadata": {},
                    }
                )
            edge = {
                "id": f"ing_{_digest([src, tgt, amt, asset, ts])}",
                "source": src,
                "target": tgt,
                "type": asset,
                "amount": amt,
                "asset": asset,
                "timestamp": ts,
                "evidence_type": "confirmed",
            }
            if _add_edge(case, edge):
                rows_added += 1
                if asset == "INR":
                    added_inr += amt

        _check_capacity(case)
        case["total_inr"] = case.get("total_inr", 0) + added_inr
        seen.append(file_hash)
        save_case(case)

    add_audit(
        case_id,
        user["email"],
        user["role"],
        "INGEST_BATCH",
        f"{file.filename} sha256={file_hash} rows={rows_added}",
        client_ip=_client_ip(request),
    )
    return IngestResult(
        status="ok",
        filename=file.filename or "",
        sha256=file_hash,
        rows=rows_added,
    )


@router.post("/webhook", response_model=WebhookResult)
async def ingest_webhook(payload: dict, request: Request, user=Depends(machine_or_staff)):
    # A machine event that names no case must not land on a seeded one.
    case_id = str(payload.get("case_id") or "")
    if not case_id:
        raise HTTPException(status_code=400, detail="case_id is required")
    if case_id not in CASES:
        raise HTTPException(status_code=404, detail="case not found")

    src = str(payload.get("source_id", "WEBHOOK_SRC"))[:MAX_ID_LEN]
    tgt = str(payload.get("target_id", "WEBHOOK_TGT"))[:MAX_ID_LEN]
    try:
        amt = float(payload.get("amount", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="amount must be a number")
    asset = str(payload.get("asset", "INR"))[:20]
    ts = str(payload.get("timestamp", ""))[:40]

    with locked_case(case_id) as case:
        if not any(n["id"] == src for n in case["nodes"]):
            case["nodes"].append(
                {
                    "id": src,
                    "type": "BankAccount",
                    "label": src,
                    "risk_score": 60,
                    "risk_tier": "HIGH",
                    "amount_inr": amt if asset == "INR" else None,
                    "amount_usdt": amt if asset != "INR" else None,
                    "timestamp": ts,
                    "metadata": {},
                }
            )
        if not any(n["id"] == tgt for n in case["nodes"]):
            case["nodes"].append(
                {
                    "id": tgt,
                    "type": "CryptoWallet",
                    "label": tgt,
                    "risk_score": 70,
                    "risk_tier": "HIGH",
                    "amount_inr": None,
                    "amount_usdt": None,
                    "timestamp": ts,
                    "metadata": {},
                }
            )

        edge = {
            "id": f"wh_{_digest([src, tgt, amt, asset, ts])}",
            "source": src,
            "target": tgt,
            "type": asset,
            "amount": amt,
            "asset": asset,
            "timestamp": ts,
            "evidence_type": "inferred",
        }
        if not _add_edge(case, edge):
            return WebhookResult(status="duplicate", received=False)

        _check_capacity(case)
        if asset == "INR":
            case["total_inr"] = case.get("total_inr", 0) + amt
        else:
            case["total_usdt"] = case.get("total_usdt", 0) + amt
        save_case(case)

    add_audit(
        case_id,
        user["email"],
        user["role"],
        "INGEST_WEBHOOK",
        f"live hop {src}->{tgt} {amt} {asset}",
        client_ip=_client_ip(request),
    )
    return WebhookResult(status="ok", received=True)
