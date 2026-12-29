"""Person records and fiat cash-out hops for one case.

A case can now hold the Indian FIR record of each suspect, mule, P2P buyer or
exchange, and each fiat-side hop from the victim's bank or UPI payment to the
receiving account, the buyer, and the exchange deposit or wallet. Every record
cites the statement row, UTR or transaction id it came from, and each hop links
to the previous hop so the money trail stays linked end to end.
"""

import json
import math
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..access import assert_case_access as _assert_case_access
from ..auth import require_staff, require_writer
from ..cashout import PERSON_ROLES, hop_to_dict, json_list, person_to_dict, trace_cashout_hops
from ..db import SessionLocal, append_audit_row, commit_record
from ..models import CasePersonRow, CashoutHopRow, EvidenceFile
from ..net import client_ip as resolve_client_ip
from ..store import add_audit, utc_now

router = APIRouter(prefix="/api/v1/cases", tags=["cashout"])

PersonRole = Literal["suspect", "mule", "buyer", "exchange"]


class PersonCreate(BaseModel):
    """Fields needed to create one person record; FIR fields may stay null."""

    name: str = Field(min_length=1, max_length=200)
    role: PersonRole
    aliases: list[str] = Field(default_factory=list, max_length=50)
    phones: list[str] = Field(default_factory=list, max_length=50)
    upi_ids: list[str] = Field(default_factory=list, max_length=50)
    bank_account: str | None = Field(default=None, max_length=64)
    ifsc: str | None = Field(default=None, max_length=20)
    pan: str | None = Field(default=None, max_length=20)
    fir_reference: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    linked_node_ids: list[str] = Field(default_factory=list, max_length=200)
    linked_edge_ids: list[str] = Field(default_factory=list, max_length=200)


class PersonUpdate(BaseModel):
    """Partial update for a person record, including new wallet/edge links."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    role: PersonRole | None = None
    aliases: list[str] | None = Field(default=None, max_length=50)
    phones: list[str] | None = Field(default=None, max_length=50)
    upi_ids: list[str] | None = Field(default=None, max_length=50)
    bank_account: str | None = Field(default=None, max_length=64)
    ifsc: str | None = Field(default=None, max_length=20)
    pan: str | None = Field(default=None, max_length=20)
    fir_reference: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    linked_node_ids: list[str] | None = Field(default=None, max_length=200)
    linked_edge_ids: list[str] | None = Field(default=None, max_length=200)


class HopCreate(BaseModel):
    """One fiat-side transfer from a party to the next party in the trail."""

    from_party: str = Field(min_length=1, max_length=200)
    to_party: str = Field(min_length=1, max_length=200)
    from_node_id: str | None = Field(default=None, max_length=200)
    to_node_id: str | None = Field(default=None, max_length=200)
    from_person_id: str | None = Field(default=None, max_length=64)
    to_person_id: str | None = Field(default=None, max_length=64)
    amount: float = Field(gt=0, allow_inf_nan=False)
    currency: str = Field(default="INR", min_length=1, max_length=12)
    occurred_at: str | None = Field(default=None, max_length=40)
    source_reference: str = Field(min_length=1, max_length=200)
    evidence_id: str | None = Field(default=None, max_length=64)
    previous_hop_id: str | None = Field(default=None, max_length=64)


class HopUpdate(BaseModel):
    """Partial update for one cash-out hop, including its trail link."""

    from_party: str | None = Field(default=None, min_length=1, max_length=200)
    to_party: str | None = Field(default=None, min_length=1, max_length=200)
    from_node_id: str | None = Field(default=None, max_length=200)
    to_node_id: str | None = Field(default=None, max_length=200)
    from_person_id: str | None = Field(default=None, max_length=64)
    to_person_id: str | None = Field(default=None, max_length=64)
    amount: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    currency: str | None = Field(default=None, min_length=1, max_length=12)
    occurred_at: str | None = Field(default=None, max_length=40)
    source_reference: str | None = Field(default=None, min_length=1, max_length=200)
    evidence_id: str | None = Field(default=None, max_length=64)
    previous_hop_id: str | None = Field(default=None, max_length=64)


def _client_ip(request: Request | None) -> str:
    """Resolve the caller IP with the shared trusted-proxy rule."""
    return resolve_client_ip(request) if request is not None else ""


def _clean_list(values: list[str]) -> list[str]:
    """Trim list values and drop blanks before storing them as JSON."""
    return [str(value).strip() for value in values if str(value).strip()]


def _required_text(value: str | None, label: str) -> str:
    """Trim a required text field and refuse a value that is empty after trimming."""
    text = (value or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail=f"{label} cannot be empty")
    return text


def _check_graph_links(case: dict[str, Any], node_ids: list[str], edge_ids: list[str]) -> None:
    """Refuse a link to a node or edge that is not in this case graph."""
    known_nodes = {str(node.get("id")) for node in case.get("nodes", []) if node.get("id")}
    known_edges = {str(edge.get("id")) for edge in case.get("edges", []) if edge.get("id")}
    bad_nodes = sorted({value for value in node_ids if value} - known_nodes)
    bad_edges = sorted({value for value in edge_ids if value} - known_edges)
    if bad_nodes:
        raise HTTPException(status_code=400, detail="Unknown linked_node_ids: " + ", ".join(bad_nodes[:10]))
    if bad_edges:
        raise HTTPException(status_code=400, detail="Unknown linked_edge_ids: " + ", ".join(bad_edges[:10]))


def _check_person(case_id: str, person_id: str | None, label: str) -> None:
    """Refuse a hop party link that names no person record in this case."""
    if not person_id:
        return
    with SessionLocal() as session:
        row = session.get(CasePersonRow, person_id)
    if row is None or row.case_id != case_id:
        raise HTTPException(status_code=400, detail=f"{label} {person_id} is not a person record of this case")


def _check_evidence(case_id: str, evidence_id: str | None) -> None:
    """Refuse an evidence link that does not name an exhibit of this case."""
    if not evidence_id:
        return
    with SessionLocal() as session:
        row = session.get(EvidenceFile, evidence_id)
    if row is None or row.case_id != case_id:
        raise HTTPException(status_code=400, detail=f"evidence_id {evidence_id} is not an exhibit of this case")


def _check_previous_hop(case_id: str, hop_id: str | None, previous_hop_id: str | None) -> None:
    """Refuse a break in the trail: previous must be another hop of this case."""
    if not previous_hop_id:
        return
    if previous_hop_id == hop_id:
        raise HTTPException(status_code=400, detail="A hop cannot follow itself")
    with SessionLocal() as session:
        row = session.get(CashoutHopRow, previous_hop_id)
    if row is None or row.case_id != case_id:
        raise HTTPException(status_code=400, detail=f"previous_hop_id {previous_hop_id} is not a cash-out hop of this case")


@router.get("/{case_id}/persons")
def list_persons(case_id: str, request: Request, user=Depends(require_staff)):
    """All person records of one case, with their graph links and FIR fields."""
    _assert_case_access(case_id, user)
    with SessionLocal() as session:
        rows = (
            session.query(CasePersonRow).filter(CasePersonRow.case_id == case_id).order_by(CasePersonRow.created_at, CasePersonRow.id).all()
        )
    add_audit(case_id, user["email"], user["role"], "READ_PERSONS", f"persons={len(rows)}", client_ip=_client_ip(request))
    return {"case_id": case_id, "persons": [person_to_dict(row) for row in rows]}


@router.post("/{case_id}/persons")
def create_person(case_id: str, payload: PersonCreate, request: Request, user=Depends(require_writer)):
    """Create one person record linked to wallets, accounts and transactions."""
    case = _assert_case_access(case_id, user, write=True)
    if payload.role not in PERSON_ROLES:
        raise HTTPException(status_code=400, detail="role must be one of: " + ", ".join(PERSON_ROLES))
    node_ids = _clean_list(payload.linked_node_ids)
    edge_ids = _clean_list(payload.linked_edge_ids)
    _check_graph_links(case, node_ids, edge_ids)
    stamp = utc_now()
    row = CasePersonRow(
        id=str(uuid.uuid4()),
        case_id=case_id,
        name=_required_text(payload.name, "name"),
        role=payload.role,
        aliases=json.dumps(_clean_list(payload.aliases)),
        phones=json.dumps(_clean_list(payload.phones)),
        upi_ids=json.dumps(_clean_list(payload.upi_ids)),
        bank_account=(payload.bank_account or "").strip() or None,
        ifsc=(payload.ifsc or "").strip().upper() or None,
        pan=(payload.pan or "").strip().upper() or None,
        fir_reference=(payload.fir_reference or "").strip() or None,
        notes=payload.notes,
        linked_node_ids=json.dumps(node_ids),
        linked_edge_ids=json.dumps(edge_ids),
        created_by=user["email"],
        created_at=stamp,
    )
    commit_record(
        row,
        {
            "case_id": case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "PERSON_CREATED",
            "details": f"person={row.id} role={row.role} name={row.name}",
            "client_ip": _client_ip(request),
        },
    )
    return person_to_dict(row)


@router.patch("/{case_id}/persons/{person_id}")
def update_person(case_id: str, person_id: str, payload: PersonUpdate, request: Request, user=Depends(require_writer)):
    """Update one person record or add new wallet/account/transaction links."""
    case = _assert_case_access(case_id, user, write=True)
    with SessionLocal() as session:
        row = session.get(CasePersonRow, person_id)
    if row is None or row.case_id != case_id:
        raise HTTPException(status_code=404, detail="Person record not found")
    changes = payload.model_dump(exclude_unset=True)
    if "linked_node_ids" in changes or "linked_edge_ids" in changes:
        node_ids = (
            _clean_list(changes["linked_node_ids"])
            if "linked_node_ids" in changes and changes["linked_node_ids"] is not None
            else json_list(row.linked_node_ids)
        )
        edge_ids = (
            _clean_list(changes["linked_edge_ids"])
            if "linked_edge_ids" in changes and changes["linked_edge_ids"] is not None
            else json_list(row.linked_edge_ids)
        )
        _check_graph_links(case, node_ids, edge_ids)
        row.linked_node_ids = json.dumps(node_ids)
        row.linked_edge_ids = json.dumps(edge_ids)
    for field in ("aliases", "phones", "upi_ids"):
        if field in changes and changes[field] is not None:
            setattr(row, field, json.dumps(_clean_list(changes[field])))
    # Nullable fields accept null so an officer can clear a wrong value; name
    # and role stay required and never take an empty value.
    for field in ("bank_account", "ifsc", "pan", "fir_reference", "notes"):
        if field in changes:
            if changes[field] is None:
                setattr(row, field, None)
            else:
                value = str(changes[field]).strip()
                if field in {"ifsc", "pan"}:
                    value = value.upper()
                setattr(row, field, value or None)
    if "name" in changes and changes["name"] is not None:
        row.name = str(changes["name"]).strip()
    if "role" in changes and changes["role"] is not None:
        row.role = str(changes["role"])
    if not row.name:
        raise HTTPException(status_code=400, detail="Person name cannot be empty")
    commit_record(
        row,
        {
            "case_id": case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "PERSON_UPDATED",
            "details": f"person={row.id} fields={','.join(sorted(changes)) or 'none'}",
            "client_ip": _client_ip(request),
        },
    )
    return person_to_dict(row)


@router.post("/{case_id}/cashout-hops")
def create_cashout_hop(case_id: str, payload: HopCreate, request: Request, user=Depends(require_writer)):
    """Add one fiat-side hop and link it to the previous hop, graph and exhibit."""
    case = _assert_case_access(case_id, user, write=True)
    if not math.isfinite(payload.amount) or payload.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be a positive finite number")
    _check_graph_links(case, [payload.from_node_id or "", payload.to_node_id or ""], [])
    _check_person(case_id, payload.from_person_id, "from_person_id")
    _check_person(case_id, payload.to_person_id, "to_person_id")
    _check_evidence(case_id, payload.evidence_id)
    hop_id = str(uuid.uuid4())
    _check_previous_hop(case_id, hop_id, payload.previous_hop_id)
    row = CashoutHopRow(
        id=hop_id,
        case_id=case_id,
        from_party=_required_text(payload.from_party, "from_party"),
        to_party=_required_text(payload.to_party, "to_party"),
        from_node_id=(payload.from_node_id or "").strip() or None,
        to_node_id=(payload.to_node_id or "").strip() or None,
        from_person_id=payload.from_person_id,
        to_person_id=payload.to_person_id,
        amount=float(payload.amount),
        currency=_required_text(payload.currency, "currency").upper(),
        occurred_at=(payload.occurred_at or "").strip() or None,
        source_reference=_required_text(payload.source_reference, "source_reference"),
        evidence_id=payload.evidence_id,
        previous_hop_id=payload.previous_hop_id,
        created_by=user["email"],
        created_at=utc_now(),
    )
    commit_record(
        row,
        {
            "case_id": case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "CASHOUT_HOP_CREATED",
            "details": f"hop={row.id} {row.from_party}->{row.to_party} {row.amount:g} {row.currency} ref={row.source_reference}",
            "client_ip": _client_ip(request),
        },
    )
    return hop_to_dict(row)


def _delete_row(case_id: str, row_id: str, model: Any, not_found: str, audit: dict[str, Any]) -> None:
    """Delete one record and write its audit row in the same transaction."""
    from ..store import AUDIT_LOGS

    with SessionLocal() as session:
        row = session.get(model, row_id)
        if row is None or row.case_id != case_id:
            raise HTTPException(status_code=404, detail=not_found)
        session.delete(row)
        entry = append_audit_row(session, **audit)
        session.commit()
    AUDIT_LOGS.append(entry)


@router.delete("/{case_id}/persons/{person_id}")
def delete_person(case_id: str, person_id: str, request: Request, user=Depends(require_writer)):
    """Delete one person record that no cash-out hop points at."""
    _assert_case_access(case_id, user, write=True)
    with SessionLocal() as session:
        row = session.get(CasePersonRow, person_id)
        if row is None or row.case_id != case_id:
            raise HTTPException(status_code=404, detail="Person record not found")
        linked = (
            session.query(CashoutHopRow)
            .filter((CashoutHopRow.from_person_id == person_id) | (CashoutHopRow.to_person_id == person_id))
            .first()
        )
        if linked is not None:
            raise HTTPException(status_code=400, detail="Person record is linked to a cash-out hop; remove the link first")
        details = f"person={row.id} name={row.name}"
    _delete_row(
        case_id,
        person_id,
        CasePersonRow,
        "Person record not found",
        {
            "case_id": case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "PERSON_DELETED",
            "details": details,
            "client_ip": _client_ip(request),
        },
    )
    return {"deleted": True, "id": person_id}


@router.patch("/{case_id}/cashout-hops/{hop_id}")
def update_cashout_hop(case_id: str, hop_id: str, payload: HopUpdate, request: Request, user=Depends(require_writer)):
    """Update one fiat hop, its amount, its links or its previous hop."""
    case = _assert_case_access(case_id, user, write=True)
    with SessionLocal() as session:
        row = session.get(CashoutHopRow, hop_id)
    if row is None or row.case_id != case_id:
        raise HTTPException(status_code=404, detail="Cash-out hop not found")
    changes = payload.model_dump(exclude_unset=True)
    for field in ("from_party", "to_party", "currency", "source_reference"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=400, detail=f"{field} cannot be empty")
    if "amount" in changes and changes["amount"] is None:
        raise HTTPException(status_code=400, detail="amount must be a positive finite number")
    if "from_node_id" in changes or "to_node_id" in changes:
        from_node = str(changes["from_node_id"] if "from_node_id" in changes else row.from_node_id or "").strip()
        to_node = str(changes["to_node_id"] if "to_node_id" in changes else row.to_node_id or "").strip()
        _check_graph_links(case, [from_node, to_node], [])
    for field in ("from_person_id", "to_person_id"):
        if field in changes:
            _check_person(case_id, changes[field], field)
    if "evidence_id" in changes:
        _check_evidence(case_id, changes["evidence_id"])
    if "previous_hop_id" in changes:
        _check_previous_hop(case_id, hop_id, changes["previous_hop_id"])
    for field in ("from_party", "to_party", "source_reference"):
        if field in changes and changes[field] is not None:
            setattr(row, field, _required_text(changes[field], field))
    if "currency" in changes and changes["currency"] is not None:
        row.currency = _required_text(changes["currency"], "currency").upper()
    if "amount" in changes and changes["amount"] is not None:
        row.amount = float(changes["amount"])
    for field in (
        "from_node_id",
        "to_node_id",
        "occurred_at",
        "from_person_id",
        "to_person_id",
        "evidence_id",
        "previous_hop_id",
    ):
        if field in changes:
            value = changes[field]
            setattr(row, field, (str(value).strip() or None) if value is not None else None)
    commit_record(
        row,
        {
            "case_id": case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "CASHOUT_HOP_UPDATED",
            "details": f"hop={row.id} fields={','.join(sorted(changes)) or 'none'}",
            "client_ip": _client_ip(request),
        },
    )
    return hop_to_dict(row)


@router.delete("/{case_id}/cashout-hops/{hop_id}")
def delete_cashout_hop(case_id: str, hop_id: str, request: Request, user=Depends(require_writer)):
    """Delete one cash-out hop; later hops that named it now show a break."""
    _assert_case_access(case_id, user, write=True)
    with SessionLocal() as session:
        row = session.get(CashoutHopRow, hop_id)
        if row is None or row.case_id != case_id:
            raise HTTPException(status_code=404, detail="Cash-out hop not found")
        details = f"hop={row.id} {row.from_party}->{row.to_party} {row.amount:g} {row.currency} ref={row.source_reference}"
    _delete_row(
        case_id,
        hop_id,
        CashoutHopRow,
        "Cash-out hop not found",
        {
            "case_id": case_id,
            "user_email": user["email"],
            "role": user["role"],
            "action": "CASHOUT_HOP_DELETED",
            "details": details,
            "client_ip": _client_ip(request),
        },
    )
    return {"deleted": True, "id": hop_id}


@router.get("/{case_id}/cashout-hops")
def list_cashout_hops(case_id: str, request: Request, user=Depends(require_staff)):
    """The full fiat money trail of one case, ordered from victim to cash-out."""
    _assert_case_access(case_id, user)
    with SessionLocal() as session:
        rows = (
            session.query(CashoutHopRow).filter(CashoutHopRow.case_id == case_id).order_by(CashoutHopRow.created_at, CashoutHopRow.id).all()
        )
    trail = trace_cashout_hops([hop_to_dict(row) for row in rows])
    add_audit(
        case_id,
        user["email"],
        user["role"],
        "READ_CASHOUT_TRAIL",
        f"hops={trail['hop_count']} chain_linked={trail['chain_linked']}",
        client_ip=_client_ip(request),
    )
    return {"case_id": case_id, **trail}
