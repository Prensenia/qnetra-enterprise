from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..access import assert_case_access
from ..auth import require_staff
from ..case_intel import PLACEHOLDER_NODE_IDS, analyze_case
from ..db import load_case_cashout_hops, load_case_persons, shared_node_cases
from ..store import add_audit

router = APIRouter(prefix="/api/v1/officer", tags=["officer"])


class AgentRequest(BaseModel):
    question: str = Field(default="", max_length=2000)


@router.post("/ai-agent/{case_id}")
def ai_agent(case_id: str, payload: AgentRequest | None = None, user=Depends(require_staff)):
    """Pre-solve the case for the expert with deterministic pattern and graph analysis.

    There is no model call here: every finding comes from the stored case graph
    and the shared-node SQL query, and the answer says which engine produced it.
    A cross-case overlap is reported only when another readable case shares a
    node; the old fixed sentence claimed overlaps on every case.
    """
    _ = payload
    case = assert_case_access(case_id, user)
    node_ids = {str(node.get("id")) for node in case.get("nodes", []) if node.get("id") and node.get("id") not in PLACEHOLDER_NODE_IDS}
    overlaps = []
    for other_id, shared in shared_node_cases(case_id, node_ids).items():
        try:
            assert_case_access(other_id, user)
        except HTTPException:
            continue
        overlaps.append({"other_case": other_id, "shared_nodes": sorted(shared)})
    result = analyze_case(case, overlaps, persons=load_case_persons(case_id), hops=load_case_cashout_hops(case_id))
    result["case_id"] = case_id
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "AGENT_ANALYSIS",
        f"risk={result['risk_score']} {result['risk_tier']} patterns={len(result['patterns'])} overlaps={len(overlaps)}",
    )
    return result
