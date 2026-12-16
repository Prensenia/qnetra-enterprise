import hashlib
import io
import json
import os
import uuid

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from ..access import assert_case_access as _assert_case_access
from ..access import claim_case
from ..auth import machine_or_staff
from ..config import MAX_UPLOAD_MB
from ..db import EVIDENCE_DIR, SessionLocal, commit_case_event
from ..models import EvidenceFile
from ..net import client_ip as resolve_client_ip
from ..store import CASES, add_audit, locked_case, utc_now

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


def _store_blob(content: bytes, digest: str):
    """Write the bytes once, content addressed, so a later check reads the bytes.

    A digest stored only in a row proves nothing: this keeps the object that
    produced it.
    """
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    blob = EVIDENCE_DIR / digest
    if not blob.exists():
        tmp = EVIDENCE_DIR / f".{digest}.part"
        tmp.write_bytes(content)
        os.replace(tmp, blob)
    return blob


def _row_locator(line: int, is_xlsx: bool) -> str:
    """Name the exact row a claim came from, so a reviewer can open it."""
    return f"sheet 1 row {line}" if is_xlsx else f"line {line}"


def _row_utr(row) -> str:
    """The transaction reference the row itself carries.

    No reference means no confirmation; the function never guesses one.
    """
    for column in ("utr", "utr_reference", "transaction_reference"):
        value = row.get(column)
        if value is None:
            continue
        text = str(value).strip()
        if text and text.lower() != "nan":
            return text[:64]
    return ""


def _provenance(evidence_id: str, locator: str, utr: str) -> dict:
    """The citation every imported node and edge must carry.

    ``confirmed`` is allowed only for a row with a stored exhibit and its own
    reference, so confidence follows the reference and not the parser's mood.
    """
    confirmed = bool(utr)
    return {
        "evidence_id": evidence_id,
        "source_locator": locator,
        "confidence": 1.0 if confirmed else 0.5,
        "verification_status": "confirmed" if confirmed else "alleged",
        "evidence_reference": utr or None,
    }


def _discard_evidence(evidence_id: str) -> None:
    """Remove an evidence row whose graph was never written.

    The blob stays: it is content addressed and may back another case's upload.
    """
    with SessionLocal() as session:
        row = session.get(EvidenceFile, evidence_id)
        if row is not None:
            session.delete(row)
            session.commit()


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
    # The caller states the digest it sent; the server never invents one.
    if not client_sha256:
        raise HTTPException(status_code=400, detail="client_sha256 is required")
    file_hash = hashlib.sha256(content).hexdigest()
    if client_sha256 != file_hash:
        raise HTTPException(status_code=400, detail="TAMPER_DETECTED")
    _assert_case_access(case_id, user)
    filename = file.filename or "ingest.csv"
    is_xlsx = filename.lower().endswith(".xlsx")

    # Cheap pre-check before anything is written: a repeat upload must not leave
    # an evidence row behind. It is re-checked under the case lock below.
    if file_hash in CASES[case_id].get("ingest_hashes", []):
        add_audit(
            case_id,
            user["email"],
            user["role"],
            "INGEST_DUPLICATE",
            f"{filename} sha256={file_hash}",
            client_ip=_client_ip(request),
        )
        return IngestResult(status="duplicate", filename=filename, sha256=file_hash, rows=0)

    try:
        # Every cell stays text: pandas retyped a 12-digit UTR as 432918475612.0,
        # and an identifier that changed shape is not the value the file carried.
        if is_xlsx:
            df = pd.read_excel(io.BytesIO(content), dtype=str)
        else:
            df = pd.read_csv(io.BytesIO(content), dtype=str)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not parse the file as CSV or XLSX")
    if len(df) > MAX_EDGES_PER_CASE:
        raise HTTPException(status_code=413, detail="File has more rows than the case edge limit")

    # Bytes and their evidence row land before any graph row is built. A node
    # must never cite a file the server did not keep.
    blob = _store_blob(content, file_hash)
    evidence = EvidenceFile(
        id=str(uuid.uuid4()),
        case_id=case_id,
        filename=filename,
        file_type=file.content_type,
        client_sha256=client_sha256,
        server_sha256=file_hash,
        storage_path=str(blob),
        size_bytes=len(content),
        uploaded_by=user["email"],
        uploaded_at_ist=utc_now(),
    )
    # A failed save raises out of this call, so no graph is written.
    commit_case_event(evidence=evidence)

    rows_added = 0
    added_inr = 0.0
    with locked_case(case_id) as case:
        # The first unit to work a case owns its scope; a later unit is refused.
        claim_case(case, user)
        seen = case.setdefault("ingest_hashes", [])
        if file_hash in seen:
            _discard_evidence(evidence.id)
            add_audit(
                case_id,
                user["email"],
                user["role"],
                "INGEST_DUPLICATE",
                f"{filename} sha256={file_hash}",
                client_ip=_client_ip(request),
            )
            return IngestResult(status="duplicate", filename=filename, sha256=file_hash, rows=0)

        for position, (_, r) in enumerate(df.iterrows(), start=2):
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
            provenance = _provenance(evidence.id, _row_locator(position, is_xlsx), _row_utr(r))
            if not any(n["id"] == src for n in case["nodes"]):
                case["nodes"].append(
                    {
                        "id": src,
                        "type": stype,
                        "label": src,
                        "risk_score": None,
                        "risk_tier": "UNSCORED",
                        "amount_inr": amt if asset == "INR" else None,
                        "amount_usdt": amt if asset != "INR" else None,
                        "timestamp": ts,
                        "metadata": {},
                        **provenance,
                    }
                )
            if not any(n["id"] == tgt for n in case["nodes"]):
                case["nodes"].append(
                    {
                        "id": tgt,
                        "type": ttype,
                        "label": tgt,
                        "risk_score": None,
                        "risk_tier": "UNSCORED",
                        "amount_inr": None,
                        "amount_usdt": None,
                        "timestamp": ts,
                        "metadata": {},
                        **provenance,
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
                "evidence_type": provenance["verification_status"],
                **provenance,
            }
            if _add_edge(case, edge):
                rows_added += 1
                if asset == "INR":
                    added_inr += amt

        _check_capacity(case)
        case["total_inr"] = case.get("total_inr", 0) + added_inr
        seen.append(file_hash)
        # The case document and its audit row are one transaction.
        commit_case_event(
            case=case,
            audit={
                "case_id": case_id,
                "user_email": user["email"],
                "role": user["role"],
                "action": "INGEST_BATCH",
                "details": f"{filename} sha256={file_hash} rows={rows_added} evidence={evidence.id}",
                "client_ip": _client_ip(request),
            },
        )
    return IngestResult(
        status="ok",
        filename=filename,
        sha256=file_hash,
        rows=rows_added,
    )


@router.post("/webhook", response_model=WebhookResult)
async def ingest_webhook(payload: dict, request: Request, user=Depends(machine_or_staff)):
    # A machine event that names no case must not land on a seeded one.
    case_id = str(payload.get("case_id") or "")
    if not case_id:
        raise HTTPException(status_code=400, detail="case_id is required")
    _assert_case_access(case_id, user)

    src = str(payload.get("source_id", "WEBHOOK_SRC"))[:MAX_ID_LEN]
    tgt = str(payload.get("target_id", "WEBHOOK_TGT"))[:MAX_ID_LEN]
    try:
        amt = float(payload.get("amount", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="amount must be a number")
    asset = str(payload.get("asset", "INR"))[:20]
    ts = str(payload.get("timestamp", ""))[:40]

    with locked_case(case_id) as case:
        claim_case(case, user)
        if not any(n["id"] == src for n in case["nodes"]):
            case["nodes"].append(
                {
                    "id": src,
                    "type": "BankAccount",
                    "label": src,
                    "risk_score": None,
                    "risk_tier": "UNSCORED",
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
                    "risk_score": None,
                    "risk_tier": "UNSCORED",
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
        commit_case_event(
            case=case,
            audit={
                "case_id": case_id,
                "user_email": user["email"],
                "role": user["role"],
                "action": "INGEST_WEBHOOK",
                "details": f"live hop {src}->{tgt} {amt} {asset}",
                "client_ip": _client_ip(request),
            },
        )
    return WebhookResult(status="ok", received=True)
