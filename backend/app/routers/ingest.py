import hashlib
import io
import json
import math
import os
import uuid
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel

from ..access import assert_case_access as _assert_case_access
from ..access import claim_case
from ..amounts import add_case_total, asset_decimals, node_amount
from ..auth import machine_or_staff
from ..config import MAX_UPLOAD_MB
from ..db import EVIDENCE_DIR, commit_case_event, get_case, lock_evidence_blob, remove_blob
from ..evidence_types import INGEST_EVIDENCE_TYPES, type_allowed
from ..models import EvidenceFile
from ..net import client_ip as resolve_client_ip
from ..store import add_audit, locked_case, utc_now

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])

# A case is a bounded record, not a log sink: a key holder must not be able to
# grow one document without limit.
MAX_NODES_PER_CASE = 2000
MAX_EDGES_PER_CASE = 5000
MAX_ID_LEN = 200

# Why: Indian bank exports use their own header names. These maps turn one
# known bank's columns into the canonical ingest schema before validation, so
# no column is silently dropped and an unknown bank is refused.
BANK_COLUMN_MAPS: dict[str, dict[str, str]] = {
    "sbi": {
        "txn date": "timestamp",
        "utr number": "utr",
        "amount (inr)": "amount",
        "debit account no": "source_id",
        "credit account no": "target_id",
    },
    "hdfc": {
        "date": "timestamp",
        "chq./ref.no.": "utr",
        "amount": "amount",
        "from account": "source_id",
        "to account": "target_id",
    },
    "icici": {
        "transaction date": "timestamp",
        "cheque/ref. no.": "utr",
        "amount (inr)": "amount",
        "from account": "source_id",
        "to account": "target_id",
    },
    "axis": {
        "tran date": "timestamp",
        "cheque no.": "utr",
        "amount (inr)": "amount",
        "debit account": "source_id",
        "credit account": "target_id",
    },
    "pnb": {
        "txn date": "timestamp",
        "utr": "utr",
        "amount": "amount",
        "from account": "source_id",
        "to account": "target_id",
    },
}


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


def _store_blob(content: bytes, digest: str) -> tuple[Path, bool]:
    """Write the bytes once, content addressed, so a later check reads the bytes.

    A digest stored only in a row proves nothing: this keeps the object that
    produced it. Returns the path and whether this call created it, so a failed
    commit can remove a blob it alone wrote.
    """
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    blob = EVIDENCE_DIR / digest
    created = False
    if not blob.exists():
        tmp = EVIDENCE_DIR / f".{digest}.{uuid.uuid4().hex}.part"
        tmp.write_bytes(content)
        os.replace(tmp, blob)
        created = True
    lock_evidence_blob(blob)
    return blob, created


def _row_locator(line: int, is_xlsx: bool) -> str:
    """Name the exact row a claim came from, so a reviewer can open it."""
    return f"sheet 1 row {line}" if is_xlsx else f"line {line}"


def _detect_bank(df) -> str:
    """Name the bank whose header map matches this file, or empty when none does.

    A statement in a bank's own column names (SBI/HDFC/ICICI) is normalised from
    its header row, so the officer does not have to send a bank label with the file.
    """
    columns = {str(col).strip().lower() for col in df.columns}
    best = ""
    best_hits = 0
    for name, mapping in BANK_COLUMN_MAPS.items():
        hits = sum(1 for key in mapping if key in columns)
        if hits > best_hits:
            best = name
            best_hits = hits
    # Two matching headers (for example Date + Amount) are not enough to pick a bank.
    return best if best_hits >= 3 else ""


def _apply_bank_map(df, bank: str | None):
    """Rename one bank's headers to the canonical schema, or refuse the bank."""
    name = (bank or "").strip().lower() or _detect_bank(df)
    if not name:
        return df
    mapping = BANK_COLUMN_MAPS.get(name)
    if mapping is None:
        raise HTTPException(
            status_code=400,
            detail="Unknown bank mapping; supported banks: " + ", ".join(sorted(BANK_COLUMN_MAPS)),
        )
    existing = set(df.columns)
    rename = {col: target for col, target in mapping.items() if col in existing and target not in existing}
    return df.rename(columns=rename) if rename else df


def _require_columns(df) -> None:
    """Stop an import whose header does not match the schema this route maps.

    A file with other column names used to import zero rows and report success.
    """
    columns = set(df.columns)
    missing = []
    if not ({"source_id", "source"} & columns):
        missing.append("source_id or source")
    if not ({"target_id", "target"} & columns):
        missing.append("target_id or target")
    if "amount" not in columns:
        missing.append("amount")
    if missing:
        raise HTTPException(
            status_code=400,
            detail="File columns do not match the ingest schema; missing: " + ", ".join(missing),
        )


def _cell(row, *names) -> str:
    """First non-empty cell among the accepted column names, as trimmed text."""
    for name in names:
        if name in row.index:
            value = row.get(name)
            if value is None:
                continue
            text = str(value).strip()
            if text and text.lower() != "nan":
                return text
    return ""


def _row_values(row, position: int, is_xlsx: bool) -> dict:
    """Map one row to the graph fields, or stop with the row locator."""
    locator = _row_locator(position, is_xlsx)
    src = _cell(row, "source_id", "source")[:MAX_ID_LEN]
    tgt = _cell(row, "target_id", "target")[:MAX_ID_LEN]
    if not src:
        raise HTTPException(status_code=400, detail=f"{locator}: source_id is empty")
    if not tgt:
        raise HTTPException(status_code=400, detail=f"{locator}: target_id is empty")
    raw_amount = _cell(row, "amount")
    try:
        amt = float(raw_amount)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{locator}: amount is not a number: {raw_amount!r}")
    if not math.isfinite(amt) or amt <= 0:
        raise HTTPException(status_code=400, detail=f"{locator}: amount must be a positive finite number: {raw_amount!r}")
    return {
        "locator": locator,
        "src": src,
        "stype": (_cell(row, "source_type") or "BankAccount")[:60],
        "tgt": tgt,
        "ttype": (_cell(row, "target_type") or "UPI")[:60],
        "amt": amt,
        "asset": (_cell(row, "asset") or "INR")[:20],
        "ts": _cell(row, "timestamp")[:40],
        "utr": _row_utr(row),
        "status": _row_status(row),
    }


def _row_status(row) -> str | None:
    """Transfer status from the row, lowercased, or None when the row has none."""
    text = _cell(row, "status").strip().lower()[:20]
    return text or None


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


@router.post("/batch", response_model=IngestResult)
async def ingest_batch(
    request: Request,
    file: UploadFile = File(...),
    case_id: str = Form(...),
    client_sha256: str = Form(None),
    bank: str | None = Form(None),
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
    _assert_case_access(case_id, user, write=True)
    filename = file.filename or "ingest.csv"
    is_xlsx = filename.lower().endswith(".xlsx")
    # The type comes from the bytes; this route accepts only CSV/XLSX text.
    allowed, detected = type_allowed(content, filename, INGEST_EVIDENCE_TYPES)
    if not allowed:
        add_audit(
            case_id,
            user["email"],
            user["role"],
            "EVIDENCE_REJECTED",
            f"type not allowed {filename} detected={detected}",
            client_ip=_client_ip(request),
        )
        raise HTTPException(status_code=400, detail=f"File type not allowed on this route: detected {detected}")

    # Cheap pre-check before anything is written: a repeat upload must not leave
    # an evidence row behind. It is re-checked under the case lock below.
    if file_hash in (get_case(case_id) or {}).get("ingest_hashes", []):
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
    df.columns = [str(c).strip().lower() for c in df.columns]
    df = _apply_bank_map(df, bank)
    _require_columns(df)
    # Every row is checked before anything is stored, so a bad row rejects the
    # whole file with its locator instead of vanishing from the import.
    rows = [_row_values(r, position, is_xlsx) for position, (_, r) in enumerate(df.iterrows(), start=2)]

    rows_added = 0
    with locked_case(case_id) as case:
        # The first unit to work a case owns its scope; a later unit is refused.
        claim_case(case, user)
        seen = case.setdefault("ingest_hashes", [])
        if file_hash in seen:
            add_audit(
                case_id,
                user["email"],
                user["role"],
                "INGEST_DUPLICATE",
                f"{filename} sha256={file_hash}",
                client_ip=_client_ip(request),
            )
            return IngestResult(status="duplicate", filename=filename, sha256=file_hash, rows=0)
        # Bytes and their evidence row land with the case and its audit row in
        # one transaction. Writing the evidence row alone used to leave an
        # exhibit with no ledger entry when the capacity check refused the file.
        blob, created = _store_blob(content, file_hash)
        uploaded_stamp = utc_now()
        evidence = EvidenceFile(
            id=str(uuid.uuid4()),
            case_id=case_id,
            filename=filename,
            file_type=detected,
            client_sha256=client_sha256,
            server_sha256=file_hash,
            storage_path=str(blob),
            size_bytes=len(content),
            uploaded_by=user["email"],
            uploaded_at_ist=uploaded_stamp,
            uploaded_at_utc=uploaded_stamp,
        )
        try:
            for values in rows:
                src = values["src"]
                stype = values["stype"]
                tgt = values["tgt"]
                ttype = values["ttype"]
                amt = values["amt"]
                asset = values["asset"]
                ts = values["ts"]
                status = values["status"]
                provenance = _provenance(evidence.id, values["locator"], values["utr"])
                if not any(n["id"] == src for n in case["nodes"]):
                    case["nodes"].append(
                        {
                            "id": src,
                            "type": stype,
                            "label": src,
                            "risk_score": None,
                            "risk_tier": "UNSCORED",
                            **node_amount(amt, asset),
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
                            **node_amount(None, None),
                            "timestamp": ts,
                            "metadata": {},
                            **provenance,
                        }
                    )
                edge = {
                    "id": f"ing_{_digest([src, tgt, amt, asset, ts, status])}",
                    "source": src,
                    "target": tgt,
                    "type": asset,
                    "amount": amt,
                    "asset": asset,
                    "decimals": asset_decimals(asset),
                    "status": status,
                    "timestamp": ts,
                    "evidence_type": provenance["verification_status"],
                    **provenance,
                }
                if _add_edge(case, edge):
                    rows_added += 1
                    add_case_total(case, asset, amt)

            _check_capacity(case)
            seen.append(file_hash)
            # The case document, its evidence row and its audit row are one transaction.
            commit_case_event(
                case=case,
                evidence=evidence,
                audit={
                    "case_id": case_id,
                    "user_email": user["email"],
                    "role": user["role"],
                    "action": "INGEST_BATCH",
                    "details": f"{filename} sha256={file_hash} rows={rows_added} evidence={evidence.id}",
                    "client_ip": _client_ip(request),
                },
            )
        except Exception:
            if created:
                remove_blob(blob)
            raise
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
    _assert_case_access(case_id, user, write=True)

    src = str(payload.get("source_id", "WEBHOOK_SRC"))[:MAX_ID_LEN]
    tgt = str(payload.get("target_id", "WEBHOOK_TGT"))[:MAX_ID_LEN]
    try:
        amt = float(payload.get("amount", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="amount must be a number")
    # A negative or non-finite amount would subtract from the case totals and
    # poison the stored JSON, so it is refused before any write.
    if not math.isfinite(amt) or amt <= 0:
        raise HTTPException(status_code=400, detail="amount must be a positive finite number")
    asset = str(payload.get("asset", "INR"))[:20]
    ts = str(payload.get("timestamp", ""))[:40]
    status = str(payload.get("status") or "").strip().lower()[:20] or None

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
                    **node_amount(amt, asset),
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
                    **node_amount(None, None),
                    "timestamp": ts,
                    "metadata": {},
                }
            )

        edge = {
            "id": f"wh_{_digest([src, tgt, amt, asset, ts, status])}",
            "source": src,
            "target": tgt,
            "type": asset,
            "amount": amt,
            "asset": asset,
            "decimals": asset_decimals(asset),
            "status": status,
            "timestamp": ts,
            "evidence_type": "inferred",
        }
        if not _add_edge(case, edge):
            return WebhookResult(status="duplicate", received=False)

        _check_capacity(case)
        add_case_total(case, asset, amt)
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
