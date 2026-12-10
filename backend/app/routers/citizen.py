import hashlib
import hmac
import io
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

import httpx
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from .. import ratelimit
from ..auth import get_current_user
from ..config import MAX_UPLOAD_MB
from ..db import EVIDENCE_DIR, SessionLocal, next_case_sequence
from ..models import EvidenceFile
from ..net import client_ip as resolve_client_ip
from ..store import CASES, add_audit, locked_case, save_case, utc_now

router = APIRouter(prefix="/api/v1/citizen", tags=["citizen"])


class HelperMessage(BaseModel):
    """Only the two roles a conversation may carry.

    The route used to splice caller-supplied messages straight into the LLM
    request, so a caller could send {"role": "system"} and rewrite the prompt.
    """

    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)


class AIHelperRequest(BaseModel):
    message: str = Field(max_length=2000)
    history: List[HelperMessage] = Field(default_factory=list, max_length=20)
    current_form: Dict[str, Any] = Field(default_factory=dict, max_length=40)
    language: str = Field(default="en-IN", max_length=10)


@router.post("/ai-helper")
def ai_helper(req: AIHelperRequest):
    msg = req.message.strip()
    msg_lower = msg.lower()
    cf = req.current_form or {}
    gemini = os.getenv("GEMINI_API_KEY")
    groq = os.getenv("GROQ_API_KEY")
    openai = os.getenv("OPENAI_API_KEY")
    if gemini or groq or openai:
        try:
            system = "You are Cyber Sahayak, a compassionate Indian cybercrime assistant. Calm the victim first. Ask one missing detail at a time. Support English, Hindi, Hinglish. Return JSON with reply, extracted_fields, suggested_quick_replies."
            if groq:
                url = "https://api.groq.com/openai/v1/chat/completions"
                headers = {"Authorization": f"Bearer {groq}"}
                model = "llama-3.1-8b-instant"
            elif openai:
                url = "https://api.openai.com/v1/chat/completions"
                headers = {"Authorization": f"Bearer {openai}"}
                model = "gpt-4o-mini"
            else:
                url = None
            if url:
                history = [m.model_dump() for m in req.history]
                payload = {
                    "model": model,
                    "messages": [{"role": "system", "content": system}] + history + [{"role": "user", "content": msg}],
                    "temperature": 0.4,
                }
                r = httpx.post(url, headers=headers, json=payload, timeout=15)
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"]
                import json

                try:
                    data = json.loads(content)
                except Exception:
                    data = {"reply": content, "extracted_fields": {}, "suggested_quick_replies": []}
                return data
        except Exception:
            pass
    extracted = {}
    import re

    m = re.search(r"(\d[\d,]*)", msg)
    if m and not cf.get("amount_inr"):
        try:
            extracted["amount_inr"] = float(m.group(1).replace(",", ""))
        except Exception:
            pass
    for bank in ["sbi", "hdfc", "icici", "axis", "pnb", "kotak", "bob", "canara", "union", "indusind", "yes", "idfc", "paytm"]:
        if bank in msg_lower and not cf.get("victim_bank"):
            extracted["bank_name"] = bank.upper()
    if "utr" in msg_lower or re.search(r"\b\d{12}\b", msg):
        utr = re.search(r"\b\d{12}\b", msg)
        if utr:
            extracted["utr"] = utr.group(0)
        elif "don't know" in msg_lower or "dont know" in msg_lower:
            extracted["utr"] = "UNKNOWN_UTR_BANK_STATEMENT_PENDING"
    if "upi" in msg_lower and "@" in msg:
        extracted["suspect_id"] = msg.split()[-1]
    if "don't know" in msg_lower or "dont know" in msg_lower:
        if not cf.get("suspect_upi"):
            extracted["suspect_upi"] = "UNKNOWN_SUSPECT_IDENTIFIER"
        if not cf.get("exchange"):
            extracted["exchange"] = "UNKNOWN_PLATFORM"

    if not cf.get("victim_bank") and "bank_name" not in extracted and "amount" not in str(cf):
        reply = "I understand this is stressful. Take a deep breath. You are not alone. First, which bank or UPI app did you use, and roughly how much money was lost?"
    elif not cf.get("narrative"):
        reply = "Thank you. Can you briefly describe how the scam happened (fake investment, digital arrest, UPI QR, etc.)?"
    elif not cf.get("utr") and not cf.get("suspect_upi"):
        reply = "Do you have the 12-digit UTR or the suspect's UPI ID / wallet address? If not, that's okay—type 'I don't know' and we'll continue."
    else:
        reply = "You're doing great. I've captured the details. Please review the form on the right and submit. Remember to call 1930 immediately."

    if "dar" in msg_lower or "scared" in msg_lower or "afraid" in msg_lower:
        reply = "I hear you, and it's completely understandable to feel scared. We will help you step by step. " + reply
    if "called" in msg_lower or "1930" in msg:
        reply = "Good job calling 1930. " + reply
    if "don't know" in msg_lower or "dont know" in msg_lower:
        reply = "No problem at all. " + reply
    if "frozen" in msg_lower or "freeze" in msg_lower:
        reply = (
            "If your own account is frozen as collateral, you can submit a 15-day representation letter to the District/State Grievance Officer under NCRP-CFCFRMS SOP Section 9. "
            + reply
        )

    quick = ["I don't know the UTR", "I don't have the suspect ID", "I already called 1930", "Help me fill the form"]
    return {"reply": reply, "extracted_fields": extracted, "suggested_quick_replies": quick}


class CitizenCaseRequest(BaseModel):
    complainant_name: str = Field(max_length=120)
    mobile: str = Field(max_length=20)
    email: str = Field(max_length=254)
    city: str = Field(max_length=80)
    scam_type: str = Field(max_length=80)
    narrative: str = Field(max_length=5000)
    incident_time: str = Field(max_length=40)
    victim_bank: str = Field(max_length=80)
    victim_upi: str = Field(max_length=120)
    suspect_upi: Optional[str] = Field(default="", max_length=120)
    suspect_wallet: Optional[str] = Field(default="", max_length=120)
    exchange: Optional[str] = Field(default="", max_length=80)
    amount_inr: float
    utrs: List[str] = Field(default_factory=list, max_length=20)
    evidence_hashes: List[str] = Field(default_factory=list, max_length=5)
    evidence_contents: List[str] = Field(default_factory=list, max_length=5)
    ncrp_id: Optional[str] = Field(default="", max_length=40)


class CitizenCaseCreated(BaseModel):
    case_id: str
    status: str
    upload_token: str


class EvidenceReceipt(BaseModel):
    status: str
    server_sha256: str
    filename: str
    size_bytes: int


@router.post("/cases", response_model=CitizenCaseCreated)
def create_citizen_case(req: CitizenCaseRequest, request: Request):
    # Public endpoint by design: a victim must be able to file without an account.
    # The number comes from a Postgres sequence, so two filings that arrive in the
    # same second can never be handed one id and overwrite each other.
    ip = resolve_client_ip(request)
    if not ratelimit.allow("citizen_case", ip or "unknown", ratelimit.CITIZEN_CASES_PER_HOUR):
        raise HTTPException(
            status_code=429,
            detail="Too many complaints filed from this address. Call 1930 or try again later.",
            headers={"Retry-After": str(ratelimit.retry_after("citizen_case", ip or "unknown"))},
        )
    case_id = f"CYB-2026-{next_case_sequence()}"
    # Bound what an anonymous caller can push through the parser.
    if len(req.evidence_contents) > 5:
        raise HTTPException(status_code=413, detail="Too many evidence blocks")
    if sum(len(c) for c in req.evidence_contents) > 2_000_000:
        raise HTTPException(status_code=413, detail="Evidence blocks exceed the size limit")
    nodes = [
        {
            "id": "VICTIM",
            "type": "BankAccount",
            "label": "Victim Account",
            "risk_score": 10,
            "risk_tier": "LOW",
            "amount_inr": req.amount_inr,
            "timestamp": req.incident_time,
            "metadata": {"name": req.complainant_name, "bank": req.victim_bank, "upi": req.victim_upi},
        }
    ]
    edges = []
    if req.suspect_upi and req.suspect_upi != "UNKNOWN_SUSPECT_IDENTIFIER":
        nodes.append(
            {
                "id": "SUSPECT_UPI",
                "type": "UPI",
                "label": req.suspect_upi,
                "risk_score": 75,
                "risk_tier": "HIGH",
                "amount_inr": req.amount_inr,
                "timestamp": req.incident_time,
                "metadata": {},
            }
        )
        edges.append(
            {
                "id": "e_v_u",
                "source": "VICTIM",
                "target": "SUSPECT_UPI",
                "type": "UPI",
                "amount": req.amount_inr,
                "asset": "INR",
                "timestamp": req.incident_time,
                "evidence_type": "confirmed",
            }
        )
    if req.suspect_wallet and req.suspect_wallet != "UNKNOWN_SUSPECT_IDENTIFIER":
        nodes.append(
            {
                "id": "SUSPECT_WALLET",
                "type": "CryptoWallet",
                "label": req.suspect_wallet,
                "risk_score": 85,
                "risk_tier": "CRITICAL",
                "amount_usdt": (req.amount_inr or 0) / 90,
                "timestamp": req.incident_time,
                "metadata": {"exchange": req.exchange},
            }
        )
        edges.append(
            {
                "id": "e_u_w",
                "source": "SUSPECT_UPI" if req.suspect_upi and req.suspect_upi != "UNKNOWN_SUSPECT_IDENTIFIER" else "VICTIM",
                "target": "SUSPECT_WALLET",
                "type": "Crypto",
                "amount": (req.amount_inr or 0) / 90,
                "asset": "USDT",
                "timestamp": req.incident_time,
                "evidence_type": "inferred",
            }
        )
    if req.exchange and req.exchange != "UNKNOWN_PLATFORM":
        nodes.append(
            {
                "id": "VASP",
                "type": "VASPExchange",
                "label": req.exchange,
                "risk_score": 60,
                "risk_tier": "HIGH",
                "amount_usdt": (req.amount_inr or 0) / 90,
                "timestamp": req.incident_time,
                "metadata": {},
            }
        )
        edges.append(
            {
                "id": "e_w_vasp",
                "source": "SUSPECT_WALLET",
                "target": "VASP",
                "type": "Exchange",
                "amount": (req.amount_inr or 0) / 90,
                "asset": "USDT",
                "timestamp": req.incident_time,
                "evidence_type": "inferred",
            }
        )
    from ..vasp_intel import enrich_node

    for n in nodes:
        enrich_node(n)
    case = {
        "case_id": case_id,
        "title": f"Citizen Complaint - {req.scam_type}",
        "description": req.narrative,
        "complainant": {"name": req.complainant_name, "mobile": req.mobile, "email": req.email, "city": req.city},
        "scam_type": req.scam_type,
        "incident_time": req.incident_time,
        "amount_inr": req.amount_inr,
        "utrs": req.utrs,
        "ncrp_id": req.ncrp_id,
        "status": "NEW_CITIZEN_REPORT",
        "created_at": utc_now(),
        "nodes": nodes,
        "edges": edges,
        "total_inr": req.amount_inr or 0,
        "total_usdt": (req.amount_inr or 0) / 90,
    }
    for content in req.evidence_contents or []:
        try:
            df = pd.read_csv(io.StringIO(content))
            for _, r in df.iterrows():
                src = str(r.get("source_id", r.get("source", "")))
                tgt = str(r.get("target_id", r.get("target", "")))
                amt = float(str(r.get("amount", 0) or 0))
                asset = str(r.get("asset", "INR"))
                ts = str(r.get("timestamp", ""))
                if src and not any(n["id"] == src for n in case["nodes"]):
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
                if tgt and not any(n["id"] == tgt for n in case["nodes"]):
                    case["nodes"].append(
                        {
                            "id": tgt,
                            "type": "VASPExchange" if "COINDCX" in tgt.upper() else "CryptoWallet",
                            "label": tgt,
                            "risk_score": 70,
                            "risk_tier": "HIGH",
                            "amount_inr": None,
                            "amount_usdt": amt if asset != "INR" else None,
                            "timestamp": ts,
                            "metadata": {},
                        }
                    )
                case["edges"].append(
                    {
                        "id": f"ev_{len(case['edges'])}",
                        "source": src,
                        "target": tgt,
                        "type": asset,
                        "amount": amt,
                        "asset": asset,
                        "timestamp": ts,
                        "evidence_type": "confirmed",
                    }
                )
        except Exception:
            pass
    case["triage_summary"] = (
        f"Q-Sahayak triage: {req.victim_bank}, amount {req.amount_inr}, UTRs {req.utrs}. Downstream platforms: {req.victim_bank}, ICICI/Paytm Mule Nodal Desk, {req.exchange or 'VASP'}."
    )
    # A short-lived token lets the anonymous complainant attach the files they
    # just filed with, without opening evidence upload to the whole internet.
    # Only its digest is stored.
    upload_token = secrets.token_urlsafe(24)
    case["upload_token_sha256"] = hashlib.sha256(upload_token.encode()).hexdigest()
    case["upload_token_expires_at"] = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat().replace("+00:00", "Z")
    save_case(case)
    add_audit(
        case_id,
        req.email,
        "Citizen",
        "CASE_SUBMITTED",
        f"{req.scam_type} amount {req.amount_inr}",
        client_ip=ip,
    )
    return CitizenCaseCreated(case_id=case_id, status="registered", upload_token=upload_token)


@router.get("/cases")
def list_citizen_cases(user=Depends(get_current_user)):
    """A citizen sees only their own complaints; staff see the queue.

    This used to return every complainant's name and email to an anonymous caller.
    """
    role = (user["role"] or "").strip().lower()
    hidden = {"upload_token", "upload_token_sha256", "upload_token_expires_at"}
    rows = [{k: v for k, v in c.items() if k not in hidden} for c in CASES.values() if c.get("complainant")]
    if role == "citizen":
        mine = [c for c in rows if (c.get("complainant", {}).get("email") or "").lower() == user["email"].lower()]
        add_audit("*", user["email"], user["role"], "READ_OWN_CASES", f"{len(mine)} case(s)")
        return mine
    add_audit("*", user["email"], user["role"], "READ_CASE_QUEUE", f"{len(rows)} case(s)")
    return rows


@router.get("/cases/{case_id}")
def get_citizen_case(case_id: str, user=Depends(get_current_user)) -> Dict[str, Any]:
    """One complaint, for the acknowledgement receipt.

    The receipt page used to read only on-device records, so a complaint filed
    against the live API opened a blank receipt.
    """
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if (user["role"] or "").strip().lower() == "citizen":
        owner = (case.get("complainant", {}).get("email") or "").lower()
        if owner != user["email"].lower():
            raise HTTPException(status_code=403, detail="Not your case")
    hidden = {"upload_token", "upload_token_sha256", "upload_token_expires_at"}
    return {k: v for k, v in case.items() if k not in hidden}


@router.post("/cases/{case_id}/evidence", response_model=EvidenceReceipt)
async def upload_evidence(
    case_id: str,
    request: Request,
    file: UploadFile = File(...),
    client_sha256: str = Form(...),
    upload_token: str = Form(None),
    authorization: str = Header(None),
):
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    ip = resolve_client_ip(request)
    if not ratelimit.allow("evidence", case_id, ratelimit.EVIDENCE_UPLOADS_PER_HOUR):
        # A case is a file, not a drop box: a leaked token must not be able to
        # push unlimited uploads through the parser.
        raise HTTPException(
            status_code=429,
            detail="Too many uploads for this case. Try again later.",
            headers={"Retry-After": str(ratelimit.retry_after("evidence", case_id))},
        )

    if upload_token:
        # The token is single-use and expires, so a leaked receipt cannot add
        # evidence to the case later.
        expected = case.get("upload_token_sha256") or ""
        expires = case.get("upload_token_expires_at") or ""
        supplied = hashlib.sha256(upload_token.encode()).hexdigest()
        if not expected or not expires or utc_now() > expires or not hmac.compare_digest(supplied, expected):
            raise HTTPException(status_code=403, detail="Invalid or expired upload token")
        user = {"email": (case.get("complainant", {}).get("email") or "citizen"), "role": "Citizen"}
    else:
        user = get_current_user(authorization)
        if (user["role"] or "").strip().lower() == "citizen":
            owner = (case.get("complainant", {}).get("email") or "").lower()
            if owner != user["email"].lower():
                raise HTTPException(status_code=403, detail="Not your case")

    content = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_UPLOAD_MB} MB")
    server_hash = hashlib.sha256(content).hexdigest()
    filename = file.filename or "evidence"
    if client_sha256 != server_hash:
        add_audit(
            case_id,
            user["email"],
            user["role"],
            "EVIDENCE_REJECTED",
            f"hash mismatch {filename}",
            client_ip=ip,
        )
        raise HTTPException(status_code=400, detail="TAMPER_DETECTED")

    # Content-addressed and write-once: the bytes are kept so the digest can be
    # re-computed at export, instead of trusted from the row that states it.
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    blob = EVIDENCE_DIR / server_hash
    if not blob.exists():
        tmp = EVIDENCE_DIR / f".{server_hash}.part"
        tmp.write_bytes(content)
        os.replace(tmp, blob)

    stamp = utc_now()
    with SessionLocal() as db:
        db.add(
            EvidenceFile(
                id=str(uuid.uuid4()),
                case_id=case_id,
                filename=filename,
                file_type=file.content_type,
                client_sha256=client_sha256,
                server_sha256=server_hash,
                storage_path=str(blob),
                size_bytes=len(content),
                uploaded_by=user["email"],
                uploaded_at_ist=stamp,
            )
        )
        db.commit()

    if upload_token:
        with locked_case(case_id) as locked:
            locked.pop("upload_token_sha256", None)
            locked.pop("upload_token_expires_at", None)
            save_case(locked)

    add_audit(
        case_id,
        user["email"],
        user["role"],
        "EVIDENCE_UPLOAD",
        f"{filename} sha256={server_hash} bytes={len(content)}",
        client_ip=ip,
    )
    return EvidenceReceipt(
        status="ok",
        server_sha256=server_hash,
        filename=filename,
        size_bytes=len(content),
    )
