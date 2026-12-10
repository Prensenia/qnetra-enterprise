from fastapi import APIRouter, Depends, HTTPException

from ..auth import require_writer
from ..models import AnalysisResult, RiskReason
from ..store import CASES, add_audit

router = APIRouter(prefix="/api/v1", tags=["analyze"])


@router.post("/analyze/{case_id}")
def analyze(case_id: str, user=Depends(require_writer)):
    case = CASES.get(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    # Every reason is measured on this case's graph. The old version returned the
    # same three rules with the same three scores for every case in the system.
    nodes = case.get("nodes", [])
    edges = case.get("edges", [])
    reasons = []

    mixers = [n for n in nodes if n.get("type") == "Mixer"]
    if mixers:
        reasons.append(RiskReason(rule="Mixer Exposure", description=f"{len(mixers)} node(s) interact with a mixing service", score=30))

    bridges = [n for n in nodes if n.get("type") == "Bridge"]
    if bridges:
        reasons.append(
            RiskReason(rule="Cross-Chain Bridge", description=f"{len(bridges)} bridge node(s) move value to another chain", score=20)
        )

    critical = [n for n in nodes if n.get("risk_tier") == "CRITICAL"]
    if critical:
        reasons.append(
            RiskReason(
                rule="Flagged Cluster",
                description=f"{len(critical)} critical-tier node(s) in this case",
                score=min(30, 10 + 5 * len(critical)),
            )
        )

    if len(edges) >= 5:
        reasons.append(RiskReason(rule="Layering Depth", description=f"{len(edges)} hops recorded in the fund-flow graph", score=20))

    total = min(100, sum(r.score for r in reasons))
    tier = "CRITICAL" if total >= 80 else "HIGH" if total >= 60 else "ELEVATED" if total >= 40 else "LOW"
    add_audit(case_id, user["email"], user["role"], "ANALYZE", f"Risk {total} {tier}")
    return AnalysisResult(
        case_id=case_id,
        risk_score=total,
        risk_tier=tier,
        risk_reasons=reasons,
        clusters=[{"id": "CRITICAL_NODES", "nodes": len(critical)}],
    )
