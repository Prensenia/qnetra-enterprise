import base64
import hashlib
import io
import re
import textwrap

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ..audit import GENESIS
from ..auth import get_current_user, require_writer
from ..net import client_ip as resolve_client_ip
from ..store import AUDIT_LOGS, CASES, add_audit

router = APIRouter(prefix="/api/v1", tags=["cases"])

DISCLAIMER = "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023."

# Client data must never reach a response header or a filename unchecked.
_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]+")
MAX_GRAPH_PNG_BYTES = 6 * 1024 * 1024
MAX_GRAPH_PNG_PIXELS = 20_000_000


def safe_filename(value: str) -> str:
    return _SAFE_ID.sub("_", str(value or "case"))[:80]


def _client_ip(request: Request | None) -> str:
    return resolve_client_ip(request) if request is not None else ""


def _png_pixels(raw: bytes) -> int:
    """Pixel count from a PNG IHDR, without an image library.

    A small file can decode into a huge bitmap, so the byte cap alone does not
    bound the memory the PDF generator may spend.
    """
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        return 0
    width = int.from_bytes(raw[16:20], "big")
    height = int.from_bytes(raw[20:24], "big")
    return width * height


def _assert_case_access(case_id: str, user: dict) -> dict:
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    if (user["role"] or "").strip().lower() == "citizen":
        owner = (case.get("complainant", {}).get("email") or "").lower()
        if owner != user["email"].lower():
            raise HTTPException(status_code=403, detail="Not your case")
    return case


@router.get("/cases/{case_id}/graph")
def get_graph(case_id: str, request: Request, user=Depends(get_current_user)):
    case = _assert_case_access(case_id, user)
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "READ_CASE_GRAPH",
        "graph opened",
        client_ip=_client_ip(request),
    )
    return {"case_id": case_id, "nodes": case["nodes"], "edges": case["edges"]}


@router.get("/cases/{case_id}/audit")
def get_audit(
    case_id: str,
    limit: int = Query(200, ge=1, le=1000),
    user=Depends(get_current_user),
):
    if case_id not in CASES:
        raise HTTPException(status_code=404, detail="Case not found")
    # A page, not the whole ledger: the response must not grow with the case.
    return [e for e in AUDIT_LOGS if e["case_id"] == case_id][-limit:]


@router.get("/cases/{case_id}/audit-trail")
def get_audit_trail(
    case_id: str,
    request: Request,
    limit: int = Query(500, ge=1, le=2000),
    user=Depends(get_current_user),
):
    """Evidence rows plus the hash-chained audit trail, in chain order.

    Each audit entry carries its own `prev_hash` and `payload_sha256`, so the
    browser can recompute the chain instead of sealing its own copy.
    """
    from ..db import SessionLocal
    from ..models import EvidenceFile

    case = _assert_case_access(case_id, user)
    del case
    entries: list[dict] = []
    evidence: list[dict] = []
    # A case view is not a contiguous slice of the ledger: rows of other cases
    # sit between two rows of this one. So each row gets the predecessor the
    # server computed for it, and the browser checks the row against that.
    # The ledger's order is (timestamp_utc, id), the same order the chain was
    # built in; the in-memory list is not guaranteed to be in it.
    ledger = sorted(AUDIT_LOGS, key=lambda row: (row["timestamp_utc"], row["id"]))
    expected_prev: dict[str, str] = {}
    chain_prev = GENESIS
    for a in ledger:
        expected_prev[a["id"]] = chain_prev
        chain_prev = a["payload_sha256"]
    with SessionLocal() as db:
        for e in db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).all():
            evidence.append(
                {
                    "id": e.id,
                    "filename": e.filename,
                    "sha256": e.server_sha256,
                    "size_bytes": e.size_bytes,
                    "uploaded_by": e.uploaded_by,
                    "timestamp_utc": e.uploaded_at_ist,
                }
            )
    for a in ledger:
        if a["case_id"] != case_id:
            continue
        entries.append(
            {
                "id": a["id"],
                "case_id": a["case_id"],
                "actor_id": a["user_email"],
                "role": a["role"],
                "client_ip": a["client_ip"],
                "action": a["action"],
                "details": a["details"],
                "timestamp_utc": a["timestamp_utc"],
                "prev_hash": a["prev_hash"],
                "payload_sha256": a["payload_sha256"],
                "expected_prev_hash": expected_prev.get(a["id"], GENESIS),
            }
        )
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "READ_AUDIT_TRAIL",
        f"{len(entries)} entries",
        client_ip=_client_ip(request),
    )
    return {
        "case_id": case_id,
        "entries": entries[-limit:],
        "evidence": evidence,
        "chain": "server",
    }


@router.get("/cases/{case_id}/correlations")
def correlations(case_id: str, user=Depends(get_current_user)):
    case = _assert_case_access(case_id, user)
    ids = {n["id"] for n in case["nodes"]}
    shared = []
    for other_id, other in CASES.items():
        if other_id == case_id:
            continue
        overlap = ids & {n["id"] for n in other["nodes"]}
        if overlap:
            shared.append({"other_case": other_id, "shared_nodes": list(overlap)})
    return {"case_id": case_id, "correlations": shared}


def _text(pdf, text, y, size=9, bold=False, indent=50, limit=105):
    """Draw text with wrapping, so a 64-character hash is never cut off."""
    for chunk in textwrap.wrap(str(text), width=limit) or [""]:
        if y < 70:
            pdf.showPage()
            y = A4[1] - 50
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        pdf.drawString(indent, y, chunk)
        y -= size + 3
    return y


@router.post("/cases/{case_id}/generate-notice")
def generate_notice(case_id: str, request: Request, payload: dict | None = None, user=Depends(require_writer)):
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    target = str((payload or {}).get("target", "VASP"))[:200]
    content = (
        f"NOTICE u/s 94 BNSS 2023 read with Section 168 BNSS 2023\n"
        f"To: {target}\nCase: {case_id}\nTraced INR: {case['total_inr']}\n"
        f"Traced USDT: {case.get('total_usdt', 0)}\nNodes: {len(case['nodes'])}\n\n{DISCLAIMER}\n"
    )
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "GENERATE_NOTICE",
        f"Notice for {target}",
        client_ip=_client_ip(request),
    )
    return {"status": "ok", "notice": content}


@router.post("/cases/{case_id}/export-pdf")
def export_pdf(case_id: str, request: Request, payload: dict | None = None, user=Depends(require_writer)):
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    graph_png = (payload or {}).get("graph_png")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    c.setFont("Helvetica-Bold", 15)
    c.drawString(50, height - 50, "Cybernautics Q-Netra - Financial Forensic Dossier")
    c.setFont("Helvetica", 9)
    c.drawString(50, height - 66, "Section 94 BNSS 2023 production notice / Section 106 BNSS 2023 restoration")
    c.setFont("Helvetica", 9)
    c.drawString(50, height - 80, f"Case: {case_id}  |  Title: {case['title']}")
    c.drawString(50, height - 94, "Section 63 BSA 2023 - Electronic Evidence Certificate")
    c.drawString(50, height - 108, f"Generated by: {user['email']} ({user['role']})")

    y = height - 130
    y = _text(c, f"Total INR: {case['total_inr']:,}", y, size=9)
    y = _text(c, f"Total USDT: {case.get('total_usdt', 0):,}", y, size=9)
    y = _text(c, f"Nodes: {len(case['nodes'])}  Edges: {len(case['edges'])}", y, size=9)
    y -= 12

    if graph_png:
        try:
            raw = base64.b64decode(str(graph_png)[: MAX_GRAPH_PNG_BYTES * 2], validate=False)
            if len(raw) > MAX_GRAPH_PNG_BYTES:
                raise ValueError("graph snapshot too large")
            pixels = _png_pixels(raw)
            if pixels > MAX_GRAPH_PNG_PIXELS:
                raise ValueError("graph snapshot dimensions too large")
            img = ImageReader(io.BytesIO(raw))
            c.drawImage(img, 50, y - 260, width=500, height=250, preserveAspectRatio=True)
            y -= 270
        except Exception:
            y = _text(c, "Graph snapshot could not be embedded", y)

    y = _text(c, "Flagged Entities", y, size=11, bold=True)
    for n in case["nodes"][:20]:
        y = _text(c, f"{n['id']} ({n['type']}) risk={n.get('risk_score')} {n.get('risk_tier')}", y, size=8)

    y = _text(c, "Chronological Hop Ledger", y, size=11, bold=True)
    for e in case["edges"][:25]:
        y = _text(c, f"{e['source']} -> {e['target']} : {e['amount']} {e['asset']} ({e.get('evidence_type')})", y, size=8)

    y = _text(c, "Chain-of-Custody Audit Hashes", y, size=11, bold=True)
    for a in AUDIT_LOGS:
        if a["case_id"] != case_id:
            continue
        y = _text(c, f"{a['timestamp_utc']} {a['action']} {a['payload_sha256']}", y, size=7)

    y -= 8
    y = _text(c, "MANDATORY DISCLAIMER", y, size=9, bold=True)
    y = _text(c, DISCLAIMER, y, size=8)
    c.save()

    pdf_bytes = buf.getvalue()
    # Audit after the artefact exists, and bind it: a ledger entry written before
    # generation would claim an export that never happened.
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "EXPORT_PDF",
        f"sha256={pdf_hash}",
        client_ip=_client_ip(request),
    )
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_filename(case_id)}_dossier.pdf"'},
    )
