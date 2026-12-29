from datetime import datetime
from pathlib import Path
import hashlib
import io
import re
import uuid

import pytz
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from ..access import assert_case_access
from ..audit import verify_anchors, verify_chain
from ..case_intel import score_wallet
from ..auth import require_writer
from ..config import AUDIT_HMAC_KEY, HOSTING_LOCATION
from ..db import (
    SessionLocal,
    commit_report_event,
    load_audit_ledger,
    load_case_cashout_hops,
    load_case_persons,
    load_evidence_blob,
)
from ..models import EvidenceFile, GeneratedReport
from ..graph_store import DILUTION_METHOD, DILUTION_METHOD_REASON
from ..net import client_ip as resolve_client_ip
from ..store import utc_now

router = APIRouter(tags=["reporting"])

DISCLAIMER = "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023."
TOOL_NAME = "Q-Netra Enterprise"
TOOL_VERSION = "1.0.0"

# P11-F02: the built-in Helvetica faces cannot draw Devanagari or the rupee sign,
# so the certificate embeds bundled Noto fonts. Noto Sans covers Latin and ₹;
# Noto Sans Devanagari is the fallback for Devanagari characters.
_FONT_DIR = Path(__file__).resolve().parents[1] / "fonts"
FONT_LATIN = "NotoSans"
FONT_LATIN_BOLD = "NotoSans-Bold"
FONT_DEVANAGARI = "NotoSansDevanagari"
FONT_DEVANAGARI_BOLD = "NotoSansDevanagari-Bold"
_LATIN_FACE = TTFont(FONT_LATIN, str(_FONT_DIR / "NotoSans-Regular.ttf"))
_LATIN_BOLD_FACE = TTFont(FONT_LATIN_BOLD, str(_FONT_DIR / "NotoSans-Bold.ttf"))
_DEVANAGARI_FACE = TTFont(FONT_DEVANAGARI, str(_FONT_DIR / "NotoSansDevanagari-Regular.ttf"))
_DEVANAGARI_BOLD_FACE = TTFont(FONT_DEVANAGARI_BOLD, str(_FONT_DIR / "NotoSansDevanagari-Bold.ttf"))
for _face in (_LATIN_FACE, _LATIN_BOLD_FACE, _DEVANAGARI_FACE, _DEVANAGARI_BOLD_FACE):
    pdfmetrics.registerFont(_face)
_LATIN_GLYPHS = set(getattr(_LATIN_FACE.face, "charToGlyph", {}))
_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]+")


def _font_runs(text: str, bold: bool) -> list[tuple[str, str]]:
    """Split text into font runs; Devanagari glyphs use the fallback face."""
    latin = FONT_LATIN_BOLD if bold else FONT_LATIN
    devanagari = FONT_DEVANAGARI_BOLD if bold else FONT_DEVANAGARI
    runs: list[tuple[str, str]] = []
    for char in text:
        font = latin if (ord(char) in _LATIN_GLYPHS or char in "\n\r\t") else devanagari
        if runs and runs[-1][1] == font:
            runs[-1] = (runs[-1][0] + char, font)
        else:
            runs.append((char, font))
    return runs


def _measure(text: str, size: float, bold: bool) -> float:
    """Measured width of mixed-script text, in points."""
    return sum(pdfmetrics.stringWidth(chunk, font, size) for chunk, font in _font_runs(text, bold))


def _draw_unicode(pdf, x: float, y: float, text: str, size: float, bold: bool = False) -> float:
    """Draw one line of Unicode text with font fallback; return the drawn width."""
    cursor = x
    for chunk, font in _font_runs(text, bold):
        pdf.setFont(font, size)
        pdf.drawString(cursor, y, chunk)
        cursor += pdfmetrics.stringWidth(chunk, font, size)
    return cursor - x


def _wrap_unicode(text: str, size: float, bold: bool, max_width: float = 560) -> list[str]:
    """Wrap by measured width, so Latin and Devanagari text never overflows."""
    lines: list[str] = []
    for paragraph in str(text).splitlines() or [""]:
        line = ""
        for word in paragraph.split(" "):
            candidate = word if not line else line + " " + word
            if _measure(candidate, size, bold) <= max_width:
                line = candidate
                continue
            if line:
                lines.append(line)
            while _measure(word, size, bold) > max_width and len(word) > 1:
                cut = 1
                while cut < len(word) and _measure(word[: cut + 1], size, bold) <= max_width:
                    cut += 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines or [""]


class Sec63Request(BaseModel):
    """Only the case identity and the two signatories come from the caller.

    Evidence rows, hashes and the risk score are read from the database and the
    case document, because a certificate must not attest a value the caller
    supplied. P17-F01: a caller-supplied graph image is not accepted at all; the
    certificate contains only server-generated content.
    """

    case_id: str = Field(max_length=64)
    target_wallet: str | None = Field(default=None, max_length=200)
    io_name: str = Field(default="Investigating Officer, Cyber Cell Chandigarh", max_length=200)
    # No vendor default: the examiner is the signed-in account, or a name the
    # caller supplies explicitly. A blank name stops the export.
    examiner_name: str | None = Field(default=None, max_length=200)
    examiner_registration: str | None = Field(default=None, max_length=120)
    lab_case_number: str | None = Field(default=None, max_length=120)


def verified_evidence(case_id: str) -> list[dict]:
    """Every evidence row for the case, with the blob re-hashed from disk or Postgres.

    Raises 409 rather than certifying a digest that the stored bytes do not
    produce.
    """
    with SessionLocal() as db:
        rows = db.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).order_by(EvidenceFile.uploaded_at_ist, EvidenceFile.id).all()
        verified: list[dict] = []
        for row in rows:
            stored = str(row.storage_path or "")
            path = Path(stored)
            # Disk first, then the Postgres copy written when EVIDENCE_STORAGE=db.
            raw = path.read_bytes() if stored and path.is_file() else load_evidence_blob(row.id)
            if raw is None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"The stored evidence file for {row.filename} is missing from the server disk, so the "
                        "Section 63 certificate cannot be issued. The SHA-256 digest in the case record is unchanged. "
                        "On the free hosting tier, the disk resets when the server restarts or redeploys."
                    ),
                )
            actual = hashlib.sha256(raw).hexdigest()
            if actual != row.server_sha256:
                raise HTTPException(
                    status_code=409,
                    detail=f"Evidence hash mismatch for {row.filename}; refusing to certify",
                )
            verified.append(
                {
                    "name": row.filename or "evidence",
                    "sha256": row.server_sha256,
                    "size": row.size_bytes or 0,
                    "uploaded_at": row.uploaded_at_utc or row.uploaded_at_ist,
                    "uploaded_by": row.uploaded_by or "",
                }
            )
        return verified


def case_risk(case: dict, target_wallet: str | None, persons: list[dict] | None = None, hops: list[dict] | None = None) -> dict:
    """The score recorded on the case graph, or computed from the graph rules.

    A stored score is printed as recorded. When none is stored, the explainable
    case-graph rules run at export time; they are printed only when at least one
    rule fires, with the rule names as the basis. A wallet that fires no rule
    stays UNSCORED, because a missing number must not become a low score. Person
    records add only the supportive link rule, same as /api/risk.
    """
    if not target_wallet:
        return {}
    nodes = case.get("nodes", [])
    # Match by node id first, then by label: citizen intake keeps the typed
    # wallet address in the label under the placeholder id SUSPECT_WALLET.
    # Both compare case-insensitively so a pasted checksummed address finds
    # the lowercase id an import stored, instead of printing no score at all.
    wanted = str(target_wallet).strip().lower()
    node = next((n for n in nodes if str(n.get("id") or "").strip().lower() == wanted), None)
    if node is None:
        node = next((n for n in nodes if str(n.get("label") or "").strip().lower() == wanted), None)
    if node is None:
        return {}
    node_id = str(node.get("id") or "")
    # Match a known-good record case-insensitively, the same rule the wallet
    # lookup uses, so the certificate prints the same verdict as /api/risk.
    excluded_ids = {wanted, node_id.strip().lower()}
    exclusion = next(
        (item for item in case.get("known_good", []) if str(item.get("wallet_address") or "").strip().lower() in excluded_ids),
        None,
    )
    if exclusion is not None:
        # The risk route reports a cleared wallet as a known-good exclusion; the
        # certificate must print the same verdict, not a score for a cleared node.
        return {
            "Target entity": node.get("label") or node_id,
            "Composite risk score": "CLEARED — KNOWN-GOOD EXCLUSION",
            "Basis": (
                f"Excluded from scoring: {exclusion.get('reason', 'no reason recorded')} "
                f"(by {exclusion.get('author', 'unknown')} at {exclusion.get('recorded_at_utc', 'unknown')})"
            ),
        }
    score = node.get("risk_score")
    if score is None or isinstance(score, str) or score == 0:
        scored = score_wallet(case, node_id, persons=persons, hops=hops)
        rules = scored.get("rule_points") or []
        if rules and int(scored.get("overall_score") or 0) > 0:
            basis = "; ".join(f"{item['rule']} +{item['points']} ({item['description']})" for item in rules)
            return {
                "Target entity": node.get("label") or node.get("id"),
                "Composite risk score": f"{scored['overall_score']}/100 ({scored['risk_level']})",
                "Basis": f"Explainable rules over the stored case graph at export: {basis}",
            }
        return {
            "Target entity": node.get("label") or node.get("id"),
            "Composite risk score": "UNSCORED (no tracer score recorded for this node)",
            "Basis": "No score has been computed for this entity",
        }
    return {
        "Target entity": node.get("label") or node.get("id"),
        "Composite risk score": f"{score}/100 ({node.get('risk_tier', 'LOW')})",
        "Basis": "Score recorded on the case graph at analysis time",
    }


@router.post("/api/report/sec63-pdf")
@router.post("/api/v1/report/sec63-pdf", include_in_schema=False)
def sec63_pdf(req: Sec63Request, request: Request, user=Depends(require_writer)):
    """Section 63(4) BSA 2023 court dossier: Part A (IO), Part B (examiner),
    SHA-256 evidence table re-verified from the stored blobs, risk reasoning.

    The certificate is built only from rows this server holds. Status convention
    (P17-F02): unknown case is 404, out-of-scope is 403, missing evidence or a
    hash that the stored bytes do not reproduce is 409.
    """
    case = assert_case_access(req.case_id, user, write=True)
    ledger, anchors = load_audit_ledger()
    verified, first_bad, legacy_rows = verify_chain(ledger, AUDIT_HMAC_KEY)
    if not verified:
        # A dossier that certifies custody over a ledger that does not verify
        # would mislead a court, so the export stops here.
        raise HTTPException(
            status_code=409,
            detail=f"Audit chain does not verify at row {first_bad}; refusing to certify",
        )
    anchors_ok, first_bad_anchor, anchors_checked = verify_anchors(anchors, ledger)
    if not anchors_ok:
        # The anchor table is the independent witness for the chain; a mismatch
        # means the stored chain itself cannot be trusted for this export.
        raise HTTPException(
            status_code=409,
            detail=f"Audit chain anchors do not verify at sequence {first_bad_anchor}; refusing to certify",
        )
    files = verified_evidence(req.case_id)
    if not files:
        raise HTTPException(
            status_code=409,
            detail="No evidence is attached to this case; attach the statement before certifying",
        )
    examiner_name = (req.examiner_name or "").strip() or str(user.get("name") or "").strip()
    if not examiner_name:
        raise HTTPException(status_code=400, detail="Examiner name is required; no default examiner is used")

    ist = pytz.timezone("Asia/Kolkata")
    ts = datetime.now(ist).strftime("%Y-%m-%d %H:%M:%S IST")
    generated_utc = utc_now()

    buf = io.BytesIO()
    # Uncompressed streams: the digest table stays copy-pasteable and grep-able in
    # the produced exhibit, which is what an examiner or an opposing expert needs.
    # Name the bundled Latin face as the initial font so ReportLab never adds
    # Helvetica to the page resources.
    # ReportLab's stub types initialFontName as float | None, but at runtime it is a font name.
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=0, initialFontName=FONT_LATIN)  # pyright: ignore[reportArgumentType]
    w, h = A4
    state = {"y": h - 55}

    def line(text, size: float = 9, bold: bool = False, gap: float = 13, indent: float = 50, colour=None):
        # Wrap by measured width instead of truncating: a cut SHA-256 digest is
        # useless in court, and mixed scripts must not run off the page.
        for chunk in _wrap_unicode(str(text), size, bold):
            if state["y"] < 70:
                c.showPage()
                state["y"] = h - 55
            if colour:
                c.setFillColorRGB(*colour)
            _draw_unicode(c, indent, state["y"], chunk, size, bold)
            if colour:
                c.setFillColorRGB(0, 0, 0)
            state["y"] -= gap

    def rule(gap=10):
        if state["y"] < 80:
            c.showPage()
            state["y"] = h - 55
        c.setStrokeColorRGB(0.6, 0.6, 0.6)
        c.line(50, state["y"], w - 50, state["y"])
        state["y"] -= gap

    # Header
    _draw_unicode(c, 50, h - 40, "Cybernautics Q-Netra - Financial Forensic Dossier", 15, bold=True)
    _draw_unicode(c, 50, h - 52, "Section 63(4) Bharatiya Sakshya Adhiniyam, 2023 - Electronic Evidence Certificate", 8)
    state["y"] = h - 75
    line(f"Case ID: {req.case_id}    Generated: {ts}", size=10, bold=True)
    line(f"Target wallet / account: {req.target_wallet or 'not attributed'}")
    line(f"Case title: {case.get('title', '')}")
    rule()

    # The disclaimer sits above the declarations so it cannot be missed.
    line("MANDATORY DISCLAIMER", size=9, bold=True, gap=12)
    line(DISCLAIMER, size=8, gap=12)
    rule()

    # Part A
    line("PART A - DECLARATION BY THE INVESTIGATING OFFICER", size=11, bold=True, gap=15)
    line("I, the undersigned Investigating Officer, do hereby certify that:", gap=14)
    line("1. The electronic record annexed hereto was produced by Q-Netra during the regular course of the", gap=12, size=8.5)
    line("   investigation of the above case, from systems operating in the ordinary course of activity.", gap=12, size=8.5)
    line("2. The computer / server resources used were operating properly at the material time; the", gap=12, size=8.5)
    if HOSTING_LOCATION:
        # The region is the operator's configured value, not a default: a
        # certificate that guesses a territory is a false attestation.
        line(f"   application and its stored data are hosted in: {HOSTING_LOCATION}.", gap=12, size=8.5)
    else:
        line("   storage region is not configured (HOSTING_LOCATION unset); this certificate makes", gap=12, size=8.5)
        line("   no claim about where the data is hosted.", gap=12, size=8.5)
    line("3. Each evidence object listed in Annexure I was re-hashed from the stored object during this", gap=12, size=8.5)
    line("   export and matched the digest recorded at capture. A mismatch stops the export.", gap=12, size=8.5)
    line("4. The duplicate electronic record is a true copy of the original, admissible under Sec 63 BSA 2023.", gap=12, size=8.5)
    line(f"Issuing authority: {req.io_name}", gap=13)
    line(
        "IO Digital Signature Certificate (DSC): not applied to this electronic copy. The printed copy is signed by the IO before filing.",
        gap=13,
        size=8.5,
    )
    line("Place / Date: Chandigarh / " + datetime.now(ist).strftime("%d-%m-%Y"), gap=16)

    # Part B
    line("PART B - CERTIFICATE OF THE DIGITAL FORENSICS EXAMINER", size=11, bold=True, gap=15)
    line("I, the undersigned examiner, certify the integrity of the digital evidence as follows:", gap=13, size=8.5)
    line(f"Tool: {TOOL_NAME} {TOOL_VERSION}. Algorithm: SHA-256 (FIPS 180-4). The server hashed every", gap=12, size=8.5)
    line("evidence object at upload, rejected any object whose digest differed from the client value, and", gap=12, size=8.5)
    line("re-computed every digest from the stored object for this export. Digests in Annexure I are those", gap=12, size=8.5)
    line("re-computed now.", gap=12, size=8.5)
    line(f"Examiner: {examiner_name} ({user['email']}, badge {user.get('badge') or 'not recorded'})", gap=13)
    line(
        f"Examiner registration: {req.examiner_registration or 'not provided'}; Lab case number: {req.lab_case_number or 'not provided'}",
        gap=13,
        size=8.5,
    )
    line("DSC stamp block: signed by hand on the printed copy; no signature is embedded here.", gap=13, size=8.5)

    # SHA table
    line("ANNEXURE I - SHA-256 EVIDENCE HASH TABLE (RE-COMPUTED AT EXPORT)", size=11, bold=True, gap=15)
    line("Object / bytes / SHA-256 digest / format", size=8, bold=True, gap=12)
    for f in files:
        digest = str(f["sha256"])
        fmt = "valid 64-hex" if re.fullmatch(r"[0-9a-fA-F]{64}", digest) else "INVALID"
        line(f"{f['name']} — {f['size']} bytes — {digest} — {fmt}", size=7, gap=11)
    line(f"Evidence objects certified: {len(files)}", size=8, gap=12)
    # Hashing proves integrity after upload, not that the source statement is genuine.
    line("Source status: uploaded victim statements and victim-declared amounts are claimed by victim", size=8, gap=12)
    line("until verified against a bank-signed document or the bank's Section 94 reply.", size=8, gap=12)
    line("Hashing proves the file did not change after upload, not that its contents are true.", size=8, gap=16)

    # P17-F01: there is no Annexure II image. A caller-supplied PNG is never
    # embedded; the certificate carries only server-generated text.

    # Risk
    line("ANNEXURE III - RISK ASSESSMENT AND STATUTORY BASIS", size=11, bold=True, gap=15)
    risk = case_risk(case, req.target_wallet, load_case_persons(req.case_id), load_case_cashout_hops(req.case_id))
    if risk:
        for key, value in risk.items():
            line(f"{key}: {value}", size=8.5, gap=12)
    else:
        line("No scored entity was named for this export; this certificate asserts no risk score.", size=8.5, gap=12)
    # The reader is told exactly what was checked, including the rows written
    # before the keyed chain existed.
    line(
        f"Audit chain: verified with the server key over {len(ledger) - legacy_rows} row(s); "
        f"{legacy_rows} earlier row(s) predate the keyed chain and were checked by link and digest only.",
        size=8,
        gap=12,
    )
    line("Statutory route: Section 94 BNSS 2023 production notice; Section 107 BNSS 2023 application", size=8.5, gap=12)
    line("to the Magistrate for attachment, forfeiture or restoration; Section 106 BNSS 2023 seizure.", size=8.5, gap=12)
    line("Proportional dilution safeguard: only the tainted proportion of any balance may be frozen;", size=8.5, gap=12)
    line("innocent customer funds and commingled exchange liquidity pools are excluded.", size=8.5, gap=15)

    # Dilution
    line("ANNEXURE IV - PROPORTIONAL DILUTION MATH", size=11, bold=True, gap=15)
    dilution = case.get("dilution") or {}
    steps = dilution.get("steps") or []
    # The method name and its one-line reason are printed on every dossier.
    line(f"Method: proportional dilution - {dilution.get('method') or DILUTION_METHOD}. Reason: {DILUTION_METHOD_REASON}", size=8, gap=12)
    if steps:
        initial = float(dilution.get("initial_taint_ratio", 0))
        line(f"Initial taint ratio: {initial * 100:.1f}%", size=8.5, gap=13)
        for i, s in enumerate(steps, 1):
            ratio = float(s.get("new_ratio", 0))
            line(
                f"Chain address {i}: {s.get('wallet_address', 'wallet')} | pre-balance {s.get('pre_balance', 0)} | "
                f"received {s.get('received_amount', 0)} | new ratio = (received x prior ratio) / (pre + received) "
                f"= {ratio * 100:.1f}%",
                size=8,
                gap=12,
            )
        final = float(dilution.get("final_ratio", 0))
        line(f"Final traceable taint: {final * 100:.1f}% of the original proceeds.", size=9, bold=True, gap=16)
    else:
        line("No dilution calculation is recorded for this case. No ratio is asserted.", size=8.5, gap=16)

    # What was and was not verified. A certificate must not imply the server
    # checked facts that came from the caller or the case graph.
    line("ANNEXURE V - VERIFICATION RECORD: WHAT WAS AND WAS NOT VERIFIED", size=11, bold=True, gap=15)
    line(
        f"VERIFIED: {len(files)} evidence object(s) were re-hashed from the stored bytes with SHA-256 and matched the digest recorded at capture.",
        size=8,
        gap=12,
    )
    line(
        f"VERIFIED: the audit chain HMAC over {len(ledger) - legacy_rows} keyed row(s); {legacy_rows} earlier row(s) checked by link and digest only; "
        f"{anchors_checked} independent anchor row(s) matched the ledger; {len(ledger) - anchors_checked} earlier row(s) predate the anchor table.",
        size=8,
        gap=12,
    )
    line(
        "NOT VERIFIED: the identity, authority or signature of the IO and examiner named above; both names are caller-supplied labels and no DSC is embedded.",
        size=8,
        gap=12,
    )
    line(
        "NOT VERIFIED: the risk score and node or edge labels are values recorded on the case graph at analysis time; the server did not independently validate them.",
        size=8,
        gap=12,
    )
    line(
        "NOT VERIFIED: the underlying bank or exchange records were not independently confirmed with that institution by this export; check each row's provenance status (alleged or confirmed).",
        size=8,
        gap=12,
    )
    line(
        "NOT VERIFIED: an uploaded victim statement and any victim-declared amount are claimed by victim; verify against a bank-signed document or the bank's Section 94 reply.",
        size=8,
        gap=12,
    )
    line(
        "NOT VERIFIED: any correlation or taint hypothesis is an analytical aid, not a finding of fact; this certificate does not adopt it.",
        size=8,
        gap=15,
    )

    # Footer
    rule()
    line(f"Generated by: {user['email']} ({user['role']}) at {generated_utc}", size=8.5, gap=12)
    _draw_unicode(c, 50, 40, "Q-Netra Enterprise Suite - BSA 2023 Sec 63(4) dossier - page " + str(c.getPageNumber()), 7)
    c.save()

    pdf_bytes = buf.getvalue()
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
    # One immutable row per export: a re-export must not erase the record of the
    # document that was filed earlier.
    report_id = f"RPT-{req.case_id}-{uuid.uuid4().hex[:12]}"

    # The report row and its ledger entry land together: an export must never be
    # recorded in one place and missing in the other.
    commit_report_event(
        GeneratedReport(
            report_id=report_id,
            case_id=req.case_id,
            pdf_sha256=pdf_hash,
            generated_by=user["email"],
            is_demo=False,
            generated_at_ist=generated_utc,
        ),
        audit={
            "case_id": req.case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "EXPORT_PDF",
            "details": f"report={report_id} sha256={pdf_hash} evidence={len(files)}",
            "client_ip": resolve_client_ip(request),
        },
    )

    filename = _SAFE_ID.sub("_", req.case_id)[:80]
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}_sec63_dossier.pdf"'},
    )
