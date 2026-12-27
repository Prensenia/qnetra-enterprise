import hashlib
import hmac
import io
import logging
import math
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import httpx
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from .. import ratelimit
from ..access import assert_case_access
from ..amounts import add_case_total, asset_decimals, node_amount
from ..auth import get_current_user, is_demo_account, refuse_demo
from ..case_intel import score_wallet, triage_summary
from ..config import DEFAULT_INTAKE_UNIT, LLM_ENABLED, MAX_UPLOAD_MB, usdt_inr_rate
from ..credentials import enabled_provider_key
from ..db import (
    EVIDENCE_DIR,
    SessionLocal,
    commit_case_event,
    evidence_db_enabled,
    get_case,
    lock_evidence_blob,
    next_case_sequence,
    page_cases,
    remove_blob,
)
from ..evidence_types import CITIZEN_EVIDENCE_TYPES, type_allowed
from ..models import EvidenceBlob, EvidenceFile
from ..net import client_ip as resolve_client_ip
from ..store import add_audit, locked_case, utc_now

logger = logging.getLogger(__name__)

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
def ai_helper(req: AIHelperRequest, request: Request):
    """Triage a complaint message, and say which engine produced the reply.

    D7: the provider keys used to be enough on their own, so victim text left the
    server without anyone asking for it. Without an explicit LLM_ENABLED the
    rules below answer and the response is labelled as rule output.

    P11-F01: the endpoint is anonymous, so it is limited per IP per hour and by
    a daily process-wide cap before any provider call can run.
    """
    ip = resolve_client_ip(request) or "unknown"
    if not ratelimit.allow("ai_helper_ip", ip, ratelimit.AI_HELPER_PER_HOUR):
        raise HTTPException(
            status_code=429,
            detail="Too many helper requests from this address. Try again later.",
            headers={"Retry-After": str(ratelimit.retry_after("ai_helper_ip", ip))},
        )
    if not ratelimit.allow("ai_helper_day", "all", ratelimit.AI_HELPER_PER_DAY, 86400):
        raise HTTPException(
            status_code=429,
            detail="The daily helper limit is reached. Try again tomorrow.",
            headers={"Retry-After": str(ratelimit.retry_after("ai_helper_day", "all", 86400))},
        )
    msg = req.message.strip()
    msg_lower = msg.lower()
    cf = req.current_form or {}
    # A key saved through the provider page lives encrypted in Postgres. It is
    # read and decrypted here, per request, and only when the LLM switch is on;
    # an env key remains a supported fallback for local work.
    keys: Dict[str, str] = {}
    if LLM_ENABLED:
        try:
            stored = enabled_provider_key()
        except RuntimeError:
            # Missing or rotated credential key: no stored key is used, and the
            # error text is not echoed because it may name the cipher state.
            stored = None
        if stored:
            keys[stored[0]] = stored[1]
        for provider, env_name in (("gemini", "GEMINI_API_KEY"), ("groq", "GROQ_API_KEY"), ("openai", "OPENAI_API_KEY")):
            keys.setdefault(provider, os.getenv(env_name) or "")
    groq = keys.get("groq")
    openai = keys.get("openai")
    gemini = keys.get("gemini")
    if LLM_ENABLED and any(keys.values()):
        try:
            system = "You are Cyber Sahayak, a compassionate Indian cybercrime assistant. Calm the victim first. Ask one missing detail at a time. Support English, Hindi, Hinglish. Return JSON with reply, extracted_fields, suggested_quick_replies."
            is_gemini = False
            if groq:
                url = "https://api.groq.com/openai/v1/chat/completions"
                headers = {"Authorization": f"Bearer {groq}"}
                model = "llama-3.1-8b-instant"
            elif openai:
                url = "https://api.openai.com/v1/chat/completions"
                headers = {"Authorization": f"Bearer {openai}"}
                model = "gpt-4o-mini"
            elif gemini:
                # A stored or env Gemini key had no branch before, so it was read and never used.
                url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
                headers = {"x-goog-api-key": gemini}
                model = "gemini-2.0-flash"
                is_gemini = True
            else:
                url = None
            if url:
                conversation = [m.model_dump() for m in req.history] + [{"role": "user", "content": msg}]
                if is_gemini:
                    payload = {
                        "systemInstruction": {"parts": [{"text": system}]},
                        "contents": [
                            {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                            for m in conversation
                        ],
                        "generationConfig": {"temperature": 0.4},
                    }
                else:
                    payload = {
                        "model": model,
                        "messages": [{"role": "system", "content": system}] + conversation,
                        "temperature": 0.4,
                    }
                r = httpx.post(url, headers=headers, json=payload, timeout=15)
                r.raise_for_status()
                if is_gemini:
                    content = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                else:
                    content = r.json()["choices"][0]["message"]["content"]
                import json

                try:
                    data = json.loads(content)
                except Exception:
                    data = {"reply": content, "extracted_fields": {}, "suggested_quick_replies": []}
                data["source"] = "llm"
                return data
        except Exception:
            # The scripted answer is a real fallback, but a silent one hid a broken provider.
            logger.warning("Q-Sahayak model call failed; answered from the scripted path", exc_info=True)
    extracted = {}
    import re

    m = re.search(r"(\d[\d,]*)", msg)
    if m and not cf.get("amount_inr"):
        try:
            extracted["amount_inr"] = float(m.group(1).replace(",", ""))
        except Exception:
            logger.warning("amount in the message could not be parsed", exc_info=True)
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
    return {
        "reply": reply,
        "extracted_fields": extracted,
        "suggested_quick_replies": quick,
        "source": "deterministic_rules",
    }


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
    amount_inr: float = Field(ge=0, allow_inf_nan=False)
    utrs: List[str] = Field(default_factory=list, max_length=20)
    evidence_hashes: List[str] = Field(default_factory=list, max_length=5)
    evidence_contents: List[str] = Field(default_factory=list, max_length=5)
    ncrp_id: Optional[str] = Field(default="", max_length=40)


class CitizenCaseCreated(BaseModel):
    case_id: str
    status: str
    upload_token: str
    # Kept for the life of the case: the receipt page reads the complaint with it
    # after the single-use upload token has been spent.
    receipt_token: str


HIDDEN_CASE_KEYS = {"upload_token", "upload_token_sha256", "upload_token_expires_at", "receipt_token_sha256"}


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _token_matches(case: dict, token: str) -> bool:
    """True when the presented token is this case's receipt or unused upload token."""
    supplied = _token_digest(token)
    for key in ("receipt_token_sha256", "upload_token_sha256"):
        expected = case.get(key) or ""
        if expected and hmac.compare_digest(supplied, expected):
            return True
    return False


class EvidenceReceipt(BaseModel):
    id: str
    status: str
    server_sha256: str
    filename: str
    size_bytes: int


def _optional_text(value: Optional[str], limit: int = 200) -> Optional[str]:
    """Trim a caller-supplied acquisition field; empty stays None."""
    text = (value or "").strip()
    return text[:limit] or None


def _filed_by(authorization: Optional[str]) -> Optional[dict]:
    """The authenticated caller behind a filing token, or None when anonymous.

    A missing or invalid token keeps filing anonymously, exactly as before. A
    demo token is refused instead: this route writes a real case row, and a
    mock session may not. The creator below comes only from this token, so a
    request body cannot set it.
    """
    if not authorization:
        return None
    try:
        user = get_current_user(authorization)
    except HTTPException:
        return None
    refuse_demo(user)
    return user


def _creator_email(user: Optional[dict]) -> Optional[str]:
    """The complainant email to record, only when the filer is a citizen.

    Staff and machine callers file on a victim's behalf; the case must not
    record them as the owner.
    """
    if user is None or (user.get("role") or "").strip().lower() != "citizen":
        return None
    return (user.get("email") or "").strip().lower() or None


def _case_evidence(case_id: str) -> List[Dict[str, Any]]:
    """Evidence metadata for a readable case, so the owner can download its id."""
    with SessionLocal() as session:
        rows = session.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all()
        return [
            {
                "id": row.id,
                "filename": row.filename,
                "sha256": row.server_sha256,
                "size_bytes": row.size_bytes,
                "uploaded_at": row.uploaded_at_utc or row.uploaded_at_ist,
            }
            for row in rows
        ]


@router.post("/cases", response_model=CitizenCaseCreated)
def create_citizen_case(req: CitizenCaseRequest, request: Request, authorization: str = Header(None)):
    creator = _creator_email(_filed_by(authorization))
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
    # A conversion needs a configured rate with a source and a date; without one
    # the crypto amount is unknown, not divided by a guessed number.
    rate = usdt_inr_rate()
    usdt_amount = round(req.amount_inr / rate, 2) if rate and req.amount_inr else None
    nodes = [
        {
            "id": "VICTIM",
            "type": "BankAccount",
            "label": "Victim Account",
            "risk_score": None,
            "risk_tier": "UNSCORED",
            **node_amount(req.amount_inr, "INR"),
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
                "risk_score": None,
                "risk_tier": "UNSCORED",
                **node_amount(req.amount_inr, "INR"),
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
                "decimals": asset_decimals("INR"),
                "timestamp": req.incident_time,
                # A typed UPI id is a victim's statement, not a stored exhibit:
                # it stays alleged until a file and a UTR back it.
                "evidence_type": "alleged",
                "verification_status": "alleged",
                "confidence": 0.5,
                "evidence_reference": None,
            }
        )
    if req.suspect_wallet and req.suspect_wallet != "UNKNOWN_SUSPECT_IDENTIFIER":
        nodes.append(
            {
                "id": "SUSPECT_WALLET",
                "type": "CryptoWallet",
                "label": req.suspect_wallet,
                # The score is filled from the tracer below; a typed address is
                # no basis for a number or a tier.
                "risk_score": None,
                "risk_tier": "UNSCORED",
                **node_amount(usdt_amount, "USDT"),
                "timestamp": req.incident_time,
                "metadata": {
                    "exchange": req.exchange,
                    "usdt_amount_status": "unknown - no USDT_INR_RATE configured"
                    if usdt_amount is None
                    else "converted at the configured rate",
                },
            }
        )
        edges.append(
            {
                "id": "e_u_w",
                "source": "SUSPECT_UPI" if req.suspect_upi and req.suspect_upi != "UNKNOWN_SUSPECT_IDENTIFIER" else "VICTIM",
                "target": "SUSPECT_WALLET",
                "type": "Crypto",
                "amount": usdt_amount,
                "asset": "USDT",
                "decimals": asset_decimals("USDT"),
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
                "risk_score": None,
                "risk_tier": "UNSCORED",
                **node_amount(usdt_amount, "USDT"),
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
                "amount": usdt_amount,
                "asset": "USDT",
                "decimals": asset_decimals("USDT"),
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
        # Intake assigns the desk that owns the complaint. An unowned complaint
        # would be readable by every unit, which is the hole this closes.
        "owner_agency": DEFAULT_INTAKE_UNIT,
        "created_at": utc_now(),
        "nodes": nodes,
        "edges": edges,
        "totals": {},
    }
    add_case_total(case, "INR", req.amount_inr or 0)
    add_case_total(case, "USDT", usdt_amount)
    if creator:
        case["created_by_email"] = creator
    for content in req.evidence_contents or []:
        try:
            df = pd.read_csv(io.StringIO(content))
            for _, r in df.iterrows():
                src = str(r.get("source_id", r.get("source", "")))
                tgt = str(r.get("target_id", r.get("target", "")))
                try:
                    amt = float(str(r.get("amount", 0) or 0))
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=400, detail="evidence row amount must be a number") from exc
                # A negative or non-finite amount would poison the stored graph
                # and the case total, so the whole complaint is refused.
                if not math.isfinite(amt) or amt <= 0:
                    raise HTTPException(status_code=400, detail="evidence row amount must be a positive finite number")
                asset = str(r.get("asset", "INR"))
                ts = str(r.get("timestamp", ""))
                raw_status = r.get("status")
                status = raw_status.strip().lower()[:20] if isinstance(raw_status, str) else ""
                if src and not any(n["id"] == src for n in case["nodes"]):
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
                if tgt and not any(n["id"] == tgt for n in case["nodes"]):
                    case["nodes"].append(
                        {
                            "id": tgt,
                            "type": "VASPExchange" if "COINDCX" in tgt.upper() else "CryptoWallet",
                            "label": tgt,
                            "risk_score": None,
                            "risk_tier": "UNSCORED",
                            **node_amount(None, None),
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
                        "decimals": asset_decimals(asset),
                        "status": status or None,
                        "timestamp": ts,
                        # Inline text is not yet a stored exhibit, so the row makes
                        # no confirmation; ingest confirms only with a UTR.
                        "evidence_type": "alleged",
                        "verification_status": "alleged",
                        "confidence": 0.5,
                        "evidence_reference": None,
                    }
                )
        except HTTPException:
            raise
        except Exception:
            logger.warning("inline evidence block could not be parsed and was skipped", exc_info=True)
    # Use the same rule engine as /api/risk so the graph node and the risk route
    # give one answer for the stored complaint.
    scored = score_wallet(case, "SUSPECT_WALLET")
    for node in case["nodes"]:
        if node["id"] != "SUSPECT_WALLET":
            continue
        node["risk_score"] = scored["overall_score"]
        node["risk_tier"] = scored["risk_level"]
        node["metadata"]["score_basis"] = scored["score_basis"]
    # Built from the nodes and edges this complaint actually produced; the old
    # fixed sentence named an ICICI/Paytm desk even when no such node existed.
    case["triage_summary"] = triage_summary(case)
    # A short-lived token lets the anonymous complainant attach the files they
    # just filed with, without opening evidence upload to the whole internet.
    # Only its digest is stored.
    upload_token = secrets.token_urlsafe(24)
    receipt_token = secrets.token_urlsafe(24)
    case["upload_token_sha256"] = _token_digest(upload_token)
    case["upload_token_expires_at"] = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat().replace("+00:00", "Z")
    # The receipt token does not burn: it is the anonymous filer's only way back
    # into the complaint once the upload token is spent.
    case["receipt_token_sha256"] = _token_digest(receipt_token)
    commit_case_event(
        case=case,
        audit={
            "case_id": case_id,
            "user_email": req.email,
            "role": "Citizen",
            "action": "CASE_SUBMITTED",
            "details": f"{req.scam_type} amount {req.amount_inr}",
            "client_ip": ip,
        },
    )
    return CitizenCaseCreated(case_id=case_id, status="registered", upload_token=upload_token, receipt_token=receipt_token)


@router.get("/cases")
def list_citizen_cases(
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user=Depends(get_current_user),
):
    """A citizen sees only their own complaints; staff see the queue.

    The queue is ordered newest first and paged before a case document is built,
    so a complaint past the first page is never hidden by an unordered slice.
    """
    role = (user["role"] or "").strip().lower()
    email = user.get("email") or ""
    # An unverified citizen still lists the complaints filed from this account;
    # cases filed without an account never had a creator and stay hidden.
    require_creator = role == "citizen" and not user.get("email_verified")
    # A demo session pages through demo rows only, a real session never sees them.
    page, total = page_cases(role, email, limit, offset, require_creator=require_creator, demo=is_demo_account(user))
    body = [{k: v for k, v in c.items() if k not in HIDDEN_CASE_KEYS} for c in page]
    action = "READ_OWN_CASES" if role == "citizen" else "READ_CASE_QUEUE"
    add_audit("*", user["email"], user["role"], action, f"{len(body)} of {total} case(s) from offset {offset}")
    return body


@router.get("/cases/{case_id}")
def get_citizen_case(
    case_id: str,
    receipt_token: str | None = Query(default=None),
    authorization: str = Header(None),
) -> Dict[str, Any]:
    """One complaint, for the acknowledgement receipt.

    The anonymous filer holds a receipt token issued with the case id; anyone
    else must be an authenticated caller that the scope rule admits.
    """
    case = get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if not (receipt_token and _token_matches(case, receipt_token)):
        case = assert_case_access(case_id, get_current_user(authorization))
    body = {k: v for k, v in case.items() if k not in HIDDEN_CASE_KEYS}
    body["evidence"] = _case_evidence(case_id)
    return body


@router.post("/cases/{case_id}/evidence", response_model=EvidenceReceipt)
async def upload_evidence(
    case_id: str,
    request: Request,
    file: UploadFile = File(...),
    client_sha256: str = Form(...),
    upload_token: str = Form(None),
    # Optional acquisition record fields (FF-09/FF-10).
    exhibit_number: Optional[str] = Form(None),
    source_custodian: Optional[str] = Form(None),
    acquisition_tool: Optional[str] = Form(None),
    acquisition_tool_version: Optional[str] = Form(None),
    captured_at: Optional[str] = Form(None),
    hash_before: Optional[str] = Form(None),
    authorization: str = Header(None),
):
    case = get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    ip = resolve_client_ip(request)
    # Authorise the caller before spending the case quota: an anonymous caller
    # with a bogus token must not be able to exhaust the owner's upload budget.
    if upload_token:
        expected = case.get("upload_token_sha256") or ""
        expires = case.get("upload_token_expires_at") or ""
        if not expected or not expires or utc_now() > expires or not hmac.compare_digest(_token_digest(upload_token), expected):
            raise HTTPException(status_code=403, detail="Invalid or expired upload token")
        user = {"email": (case.get("complainant", {}).get("email") or "citizen"), "role": "Citizen"}
    else:
        user = get_current_user(authorization)
        # The token branch above is the designed anonymous path and names its own
        # case; every other caller goes through the same scope rule as the rest.
        # A demo token is refused here too: evidence upload is a write.
        refuse_demo(user)
        assert_case_access(case_id, user, write=True)
    if not ratelimit.allow("evidence", case_id, ratelimit.EVIDENCE_UPLOADS_PER_HOUR):
        # A case is a file, not a drop box: a leaked token must not be able to
        # push unlimited uploads through the parser.
        raise HTTPException(
            status_code=429,
            detail="Too many uploads for this case. Try again later.",
            headers={"Retry-After": str(ratelimit.retry_after("evidence", case_id))},
        )

    content = await file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_UPLOAD_MB} MB")
    server_hash = hashlib.sha256(content).hexdigest()
    filename = file.filename or "evidence"
    # The type comes from the bytes, and this route accepts only its allowlist.
    allowed, detected = type_allowed(content, filename, CITIZEN_EVIDENCE_TYPES)
    if not allowed:
        add_audit(
            case_id,
            user["email"],
            user["role"],
            "EVIDENCE_REJECTED",
            f"type not allowed {filename} detected={detected}",
            client_ip=ip,
        )
        raise HTTPException(status_code=400, detail=f"File type not allowed on this route: detected {detected}")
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

    stamp = utc_now()
    acquisition = (
        f" exhibit={_optional_text(exhibit_number) or '-'}"
        f" custodian={_optional_text(source_custodian) or '-'}"
        f" tool={_optional_text(acquisition_tool) or '-'}"
        f" tool_version={_optional_text(acquisition_tool_version) or '-'}"
        f" captured_at={_optional_text(captured_at) or '-'}"
        f" hash_before={_optional_text(hash_before, 128) or '-'}"
    )
    audit = {
        "case_id": case_id,
        "user_email": user["email"],
        "role": user["role"],
        "action": "EVIDENCE_UPLOAD",
        "details": f"{filename} sha256={server_hash} bytes={len(content)} type={detected}{acquisition}",
        "client_ip": ip,
    }

    def store_blob() -> tuple[Path, bool]:
        """Write the content-addressed blob once; say whether this call created it."""
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        blob_path = EVIDENCE_DIR / server_hash
        created = False
        if not blob_path.exists():
            # Two requests for the same bytes race here, so each one writes its own
            # temp file. A shared temp name made the second move fail on Windows.
            tmp = EVIDENCE_DIR / f".{server_hash}.{uuid.uuid4().hex}.part"
            tmp.write_bytes(content)
            try:
                os.replace(tmp, blob_path)
                created = True
            except OSError:
                # The blob is content-addressed: if the other request stored it
                # first, the bytes on disk are equal and this move can be dropped.
                if not blob_path.exists():
                    raise
                tmp.unlink(missing_ok=True)
        lock_evidence_blob(blob_path)
        return blob_path, created

    def evidence_blob_row(evidence: EvidenceFile) -> EvidenceBlob | None:
        """Optional Postgres copy of the bytes, on when EVIDENCE_STORAGE=db."""
        if not evidence_db_enabled():
            return None
        return EvidenceBlob(evidence_id=evidence.id, sha256=server_hash, size_bytes=len(content), content=content)

    def evidence_row(blob_path: Path) -> EvidenceFile:
        """Build the evidence row for a stored blob."""
        return EvidenceFile(
            id=str(uuid.uuid4()),
            case_id=case_id,
            filename=filename,
            file_type=detected,
            client_sha256=client_sha256,
            server_sha256=server_hash,
            storage_path=str(blob_path),
            size_bytes=len(content),
            uploaded_by=user["email"],
            uploaded_at_ist=stamp,
            uploaded_at_utc=stamp,
            exhibit_number=_optional_text(exhibit_number),
            source_custodian=_optional_text(source_custodian),
            acquisition_tool=_optional_text(acquisition_tool),
            acquisition_tool_version=_optional_text(acquisition_tool_version),
            captured_at=_optional_text(captured_at),
            hash_before=_optional_text(hash_before, 128),
        )

    # The check, the burn, the row and the custody entry are one critical section:
    # two uploads racing on one token must not both see it unspent. The token is
    # checked before the blob is written, so a refused upload leaves no orphan.
    if upload_token:
        with locked_case(case_id) as locked:
            expected = locked.get("upload_token_sha256") or ""
            expires = locked.get("upload_token_expires_at") or ""
            if not expected or not expires or utc_now() > expires or not hmac.compare_digest(_token_digest(upload_token), expected):
                raise HTTPException(status_code=403, detail="Invalid or expired upload token")
            blob, created = store_blob()
            evidence = evidence_row(blob)
            blob_row = evidence_blob_row(evidence)
            locked.pop("upload_token_sha256", None)
            locked.pop("upload_token_expires_at", None)
            try:
                commit_case_event(case=locked, evidence=evidence, evidence_blob=blob_row, audit=audit)
            except Exception:
                if created:
                    remove_blob(blob)
                raise
    else:
        blob, created = store_blob()
        evidence = evidence_row(blob)
        blob_row = evidence_blob_row(evidence)
        try:
            commit_case_event(evidence=evidence, evidence_blob=blob_row, audit=audit)
        except Exception:
            if created:
                remove_blob(blob)
            raise
    return EvidenceReceipt(
        id=evidence.id,
        status="ok",
        server_sha256=server_hash,
        filename=filename,
        size_bytes=len(content),
    )
