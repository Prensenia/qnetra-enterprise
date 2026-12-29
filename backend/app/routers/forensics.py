import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from neo4j import Driver
from pydantic import BaseModel, Field

from ..access import assert_case_access
from ..auth import is_read_only, refuse_demo, require_staff, require_writer
from ..config import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER, USE_NEO4J
from ..db import commit_case_event
from ..graph_store import DILUTION_METHOD, dilution, get_hops, risk
from ..store import add_audit, locked_case, utc_now

logger = logging.getLogger(__name__)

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


# Known graph labels: a label-less match could hit any node type in the store.
NEO4J_MATCH_LABELS = ["Wallet", "Bank", "Exchange", "Bridge", "Mixer", "Victim"]
NEO4J_HOP_CAP = 3


def _node_id(node) -> str:
    """Stable id for a Neo4j node: wallet address or bank account number."""
    return str(node.get("address") or node.get("account_number") or getattr(node, "id", ""))


def _neo4j_hops(driver, wallet_id: str, hop_limit: int = NEO4J_HOP_CAP) -> dict:
    """Read both hop directions from Neo4j with labels, dedupe and null gaps.

    Kept separate from the route so the record parser is testable with a fake
    driver: no live Neo4j is required to prove the shape.
    """
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    seen_edges: set[str] = set()
    matched_labels: set[str] = set()
    with driver.session() as session:
        queries = (
            (
                "outbound",
                f"MATCH path = (start)-[r:SENDS_TO*1..{hop_limit}]->(downstream) WHERE (start.address = $w OR start.account_number = $w) AND any(lbl IN labels(start) WHERE lbl IN $labels) RETURN path LIMIT 500",
            ),
            (
                "inbound",
                f"MATCH path = (start)<-[r:SENDS_TO*1..{hop_limit}]-(upstream) WHERE (start.address = $w OR start.account_number = $w) AND any(lbl IN labels(start) WHERE lbl IN $labels) RETURN path LIMIT 500",
            ),
        )
        for direction, cypher in queries:
            for record in session.run(cypher, w=wallet_id, labels=NEO4J_MATCH_LABELS):
                path = record["path"]
                for node in path.nodes:
                    nid = _node_id(node)
                    labels = list(getattr(node, "labels", []) or [])
                    if nid == wallet_id:
                        matched_labels.update(labels)
                    nodes[nid] = {
                        "id": nid,
                        "type": labels[0] if labels else "NODE",
                        "label": node.get("name") or node.get("label") or nid,
                    }
                for rel in path.relationships:
                    rid = str(rel.id)
                    if rid in seen_edges:
                        continue
                    seen_edges.add(rid)
                    edges.append(
                        {
                            "id": rid,
                            "source": _node_id(rel.start_node),
                            "target": _node_id(rel.end_node),
                            "tx_hash": rel.get("tx_hash"),
                            "amount": rel.get("amount"),
                            "token": rel.get("token"),
                            "timestamp": rel.get("timestamp"),
                            # Missing chain proof is explicit null, never omitted.
                            "block_number": rel.get("block_number"),
                            "confirmations": rel.get("confirmations"),
                            "direction": direction,
                        }
                    )
    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "source": "neo4j",
        "hop_limit": hop_limit,
        "inbound_hop_limit": hop_limit,
        "matched_labels": sorted(matched_labels),
    }


@router.get("/api/hops/{wallet_id}")
def hops(wallet_id: str, user=Depends(require_staff)):
    """Hops for one wallet, from Neo4j when live and stored exhibits otherwise.

    P03-F01: the stored case that names the wallet must pass the same scope
    guard as any other case read. A wallet in no stored case returns 200 empty.
    N-04: the caller's own unit is preferred when two units name the wallet.
    """
    stored = get_hops(wallet_id, agency=str(user.get("agency") or ""))
    case_id = stored.get("case_id")
    if not case_id:
        add_audit(
            "*",
            user["email"],
            user["role"],
            "READ_HOPS",
            f"wallet={wallet_id} source={stored.get('source')} edges=0",
        )
        return stored
    assert_case_access(str(case_id), user)
    result = None
    driver = _driver
    if USE_NEO4J and driver is not None and neo4j_available():
        try:
            result = _neo4j_hops(driver, wallet_id)
        except Exception:
            # Neo4j is optional here; the fallback is correct, a silent one is not.
            logger.warning("Neo4j hop read failed; answered from the stored case", exc_info=True)
    if result is None:
        result = stored
    else:
        # Keep the audit row attached to the case whose access check admitted
        # the read; Neo4j answers have no case id of their own.
        result["case_id"] = case_id
    add_audit(
        result.get("case_id") or "*",
        user["email"],
        user["role"],
        "READ_HOPS",
        f"wallet={wallet_id} source={result.get('source')} edges={len(result.get('edges', []))}",
    )
    return result


class DilutionHop(BaseModel):
    wallet_address: str = Field(max_length=200)
    pre_balance: float = Field(ge=0, allow_inf_nan=False)
    received_amount: float = Field(ge=0, allow_inf_nan=False)


class DilutionRequest(BaseModel):
    # When given, the result is stored on the case so the s.63 dossier reads
    # the same numbers the officer saw on screen.
    case_id: str | None = Field(default=None, max_length=64)
    initial_taint_ratio: float = Field(ge=0, le=1, allow_inf_nan=False)
    hops: List[DilutionHop] = Field(max_length=500)


@router.post("/api/dilution/calculate")
def calc_dilution(req: DilutionRequest, user=Depends(require_staff)):
    """Compute proportional dilution and record it with its inputs and author."""
    if req.case_id:
        assert_case_access(req.case_id, user, write=True)
        # Storing the result mutates the case and audits it, so a read-only role
        # must not be admitted here even though the route needs only staff, and a
        # demo session may not store anything at all.
        if is_read_only(str(user.get("role") or "")):
            raise HTTPException(status_code=403, detail="Read-only role cannot write")
        refuse_demo(user)
    hops_list = [h.model_dump() for h in req.hops]
    try:
        result = dilution(req.initial_taint_ratio, hops_list)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    details = f"initial={req.initial_taint_ratio} hops={len(hops_list)} final={result['final_ratio']:.6f}"
    if req.case_id:
        record = {
            **result,
            "method": DILUTION_METHOD,
            "author": user["email"],
            "recorded_at_utc": utc_now(),
            "hop_inputs": hops_list,
        }
        with locked_case(req.case_id) as case:
            case["dilution"] = record
            commit_case_event(
                case=case,
                audit={
                    "case_id": req.case_id,
                    "user_email": user["email"],
                    "role": user["role"],
                    "action": "CALCULATE_DILUTION",
                    "details": details,
                },
            )
        return record
    add_audit("*", user["email"], user["role"], "CALCULATE_DILUTION", details)
    return result


class KnownGoodRequest(BaseModel):
    wallet_id: str = Field(max_length=200)
    reason: str = Field(max_length=500)


@router.post("/api/v1/cases/{case_id}/known-good")
def mark_known_good(case_id: str, req: KnownGoodRequest, user=Depends(require_writer)):
    """Record a reasoned benign-entity exclusion on the case and audit it."""
    assert_case_access(case_id, user, write=True)
    reason = req.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A reason is required to clear an entity")
    wallet_id = req.wallet_id.strip()
    if not wallet_id:
        raise HTTPException(status_code=422, detail="wallet_id is required")
    record = {
        "wallet_address": wallet_id,
        "reason": reason,
        "author": user["email"],
        "recorded_at_utc": utc_now(),
    }
    with locked_case(case_id) as case:
        # One clearing record per wallet in any letter case; a new reason
        # replaces the old one instead of leaving a stale duplicate behind.
        entries = [
            item
            for item in case.get("known_good", [])
            if str(item.get("wallet_address") or "").strip().lower() != wallet_id.lower()
        ]
        entries.append(record)
        case["known_good"] = entries
        commit_case_event(
            case=case,
            audit={
                "case_id": case_id,
                "user_email": user["email"],
                "role": user["role"],
                "action": "MARK_KNOWN_GOOD",
                "details": f"wallet={wallet_id} reason={reason}",
            },
        )
    return record


@router.get("/api/risk/{wallet_id}")
def risk_endpoint(wallet_id: str, user=Depends(require_staff)):
    """Risk from the stored trace; UNSCORED when no chain source is configured.

    P03-F01: a wallet found in a stored case passes that case's scope guard; a
    wallet in no stored case returns the existing unscored empty answer.
    N-04: the caller's own unit is preferred when two units name the wallet.
    """
    result = risk(wallet_id, agency=str(user.get("agency") or ""))
    if result.get("case_id"):
        assert_case_access(str(result["case_id"]), user)
    add_audit(result.get("case_id") or "*", user["email"], user["role"], "READ_RISK", wallet_id)
    return result
