from typing import List

from fastapi import APIRouter, Depends
from neo4j import Driver
from pydantic import BaseModel

from ..auth import require_staff
from ..config import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER, USE_NEO4J
from ..graph_store import dilution, get_hops, risk
from ..store import CASES, add_audit

router = APIRouter(tags=["forensics"])

_driver: Driver | None = None
if USE_NEO4J:
    try:
        from neo4j import GraphDatabase

        # Short timeout: an unreachable Neo4j must not hold an HTTP request open.
        _driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD), connection_timeout=3)
    except Exception:
        _driver = None


def neo4j_available():
    if _driver is None:
        return False
    try:
        with _driver.session() as s:
            s.run("RETURN 1").consume()
        return True
    except Exception:
        return False


@router.get("/api/hops/{wallet_id}")
def hops(wallet_id: str, user=Depends(require_staff)):
    driver = _driver
    if USE_NEO4J and driver is not None and neo4j_available():
        try:
            with driver.session() as session:
                res = session.run(
                    "MATCH path = (start {address: $w})-[r:SENDS_TO*1..3]->(downstream) RETURN path LIMIT 500",
                    w=wallet_id,
                )
                nodes, edges = {}, []
                for record in res:
                    path = record["path"]
                    for n in path.nodes:
                        nid = n.get("address") or n.get("account_number") or str(n.id)
                        ntype = list(n.labels)[0] if n.labels else "NODE"
                        nodes[nid] = {"id": nid, "type": ntype, "label": n.get("name") or n.get("label") or nid}
                    for r in path.relationships:
                        edges.append(
                            {
                                "id": str(r.id),
                                "source": r.start_node.get("address") or r.start_node.get("account_number"),
                                "target": r.end_node.get("address") or r.end_node.get("account_number"),
                                "tx_hash": r.get("tx_hash"),
                                "amount": r.get("amount"),
                                "token": r.get("token"),
                                "timestamp": r.get("timestamp"),
                            }
                        )
                return {"nodes": list(nodes.values()), "edges": edges, "source": "neo4j"}
        except Exception:
            pass
    return get_hops(wallet_id)


class DilutionHop(BaseModel):
    wallet_address: str
    pre_balance: float
    received_amount: float


class DilutionRequest(BaseModel):
    initial_taint_ratio: float
    hops: List[DilutionHop]


@router.post("/api/dilution/calculate")
def calc_dilution(req: DilutionRequest, user=Depends(require_staff)):
    hops_list = [h.model_dump() for h in req.hops]
    return dilution(req.initial_taint_ratio, hops_list)


def _risk_from_case(wallet_id: str):
    """Score the wallet from the case graph, so the inspector and the graph agree."""
    for case in CASES.values():
        for node in case.get("nodes", []):
            if node.get("id") != wallet_id:
                continue
            score = int(node.get("risk_score") or 0)
            tier = node.get("risk_tier") or ("CRITICAL" if score >= 80 else "HIGH" if score >= 60 else "ELEVATED" if score >= 40 else "LOW")
            breakdown = {}
            if any(n.get("type") == "Mixer" for n in case["nodes"]):
                breakdown["case_has_mixer"] = True
            if any(n.get("type") == "Bridge" for n in case["nodes"]):
                breakdown["case_has_bridge"] = True
            return {
                "wallet_address": wallet_id,
                "overall_score": score,
                "risk_level": tier,
                "score_breakdown": breakdown,
                "case_id": case["case_id"],
                "label": node.get("label"),
                "source": "case_graph",
                "legal_disclaimer": "This is an analytical lead, not a final finding of guilt.",
            }
    return None


@router.get("/api/risk/{wallet_id}")
def risk_endpoint(wallet_id: str, user=Depends(require_staff)):
    found = _risk_from_case(wallet_id)
    if found:
        add_audit("*", user["email"], user["role"], "READ_RISK", wallet_id)
        return found
    result = risk(wallet_id)
    result["source"] = "fallback_rules"
    return result
