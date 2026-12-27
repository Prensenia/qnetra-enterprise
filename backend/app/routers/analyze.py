from fastapi import APIRouter, Depends

from ..access import assert_case_access
from ..auth import require_writer
from ..case_intel import analyze_case
from ..db import load_case_cashout_hops, load_case_persons
from ..models import AnalysisResult, RiskReason
from ..store import add_audit

router = APIRouter(prefix="/api/v1", tags=["analyze"])


@router.post("/analyze/{case_id}")
def analyze(case_id: str, user=Depends(require_writer)):
    """Return the explainable case analysis computed from this case's own graph."""
    case = assert_case_access(case_id, user, write=True)
    result = analyze_case(case, persons=load_case_persons(case_id), hops=load_case_cashout_hops(case_id))
    reasons = [RiskReason(rule=item["rule"], description=item["description"], score=int(item["score"])) for item in result["risk_reasons"]]
    add_audit(case_id, user["email"], user["role"], "ANALYZE", f"Risk {result['risk_score']} {result['risk_tier']}")
    return AnalysisResult(
        case_id=case_id,
        risk_score=result["risk_score"],
        risk_tier=result["risk_tier"],
        risk_reasons=reasons,
        clusters=[{"id": cluster["id"], "nodes": cluster["size"]} for cluster in result["clusters"]],
        scam_patterns=result.get("scam_patterns", []),
    )
