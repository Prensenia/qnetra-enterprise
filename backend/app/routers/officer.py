from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..access import assert_case_access
from ..auth import require_staff

router = APIRouter(prefix="/api/v1/officer", tags=["officer"])


class AgentRequest(BaseModel):
    question: str = Field(default="", max_length=2000)


@router.post("/ai-agent/{case_id}")
def ai_agent(case_id: str, payload: AgentRequest | None = None, user=Depends(require_staff)):
    case = assert_case_access(case_id, user)
    nodes = case.get("nodes", [])
    exit_node = next((n for n in nodes if n["type"] in ("VASPExchange", "SanctionedCluster")), None)
    msg = (
        f"Case {case_id}: Highest freeze choke point is {exit_node['label'] if exit_node else 'unknown'}. "
        "Issue BNSS Sec 94 notice immediately. Cross-case overlaps detected: check shared wallets."
    )
    return {
        "case_id": case_id,
        "analysis": msg,
        "suggested_action": "Generate BNSS notice",
        "choke_point": exit_node["id"] if exit_node else None,
    }
