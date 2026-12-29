"""Person records and fiat cash-out hops: records, links, trail and scoring."""

import hashlib
import io
import uuid

import pytest

pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from app import ratelimit  # noqa: E402
from app.cashout import trace_cashout_hops  # noqa: E402

CASE_BODY = {
    "complainant_name": "Cashout Trail Fixture",
    "mobile": "9000000042",
    "email": "cashout.trail@citizen.in",
    "city": "Chandigarh",
    "scam_type": "UPI fraud",
    "narrative": "cash-out trail fixture",
    "incident_time": "2026-12-12T10:00:00+05:30",
    "victim_bank": "SBI",
    "victim_upi": "cashout.victim@upi",
    "suspect_upi": "cashout.receiver@upi",
    "amount_inr": 25000,
}


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _fresh_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()


def _login(client, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if res.status_code != 200:
        pytest.skip(f"seed account unavailable: {res.status_code}")
    return res.json()["access_token"]


@pytest.fixture(scope="module")
def admin_headers(client):
    return {"Authorization": f"Bearer {_login(client, 'admin@cybernautics.in', 'Admin@123')}"}


@pytest.fixture(scope="module")
def auditor_headers(client):
    return {"Authorization": f"Bearer {_login(client, 'auditor@cybernautics.in', 'Auditor@123')}"}


def _file_case(client) -> str:
    res = client.post("/api/v1/citizen/cases", json={**CASE_BODY, "email": f"cashout.{uuid.uuid4().hex[:8]}@citizen.in"})
    assert res.status_code == 200, res.text
    return str(res.json()["case_id"])


def _cleanup(case_id: str) -> None:
    """Remove this test's new records only; evidence rows are write-once."""
    from app.db import SessionLocal
    from app.models import CasePersonRow, CashoutHopRow

    with SessionLocal() as session:
        session.query(CashoutHopRow).filter(CashoutHopRow.case_id == case_id).delete(synchronize_session=False)
        session.query(CasePersonRow).filter(CasePersonRow.case_id == case_id).delete(synchronize_session=False)
        session.commit()


def _ingest_for_evidence(client, headers, case_id: str) -> str:
    """Ingest one statement row and return its stored evidence id."""
    from app.db import SessionLocal
    from app.models import EvidenceFile

    content = (
        "source_id,target_id,source_type,target_type,amount,asset,timestamp,utr\n"
        f"VICTIM,ACC_RECV,BankAccount,UPI,25000,INR,2026-12-12T10:00:00+05:30,{uuid.uuid4().hex[:12]}\n"
    ).encode()
    res = client.post(
        "/api/v1/ingest/batch",
        headers=headers,
        files={"file": ("statement.csv", io.BytesIO(content), "text/csv")},
        data={"case_id": case_id, "client_sha256": hashlib.sha256(content).hexdigest()},
    )
    assert res.status_code == 200, res.text
    with SessionLocal() as session:
        row = session.query(EvidenceFile).filter(EvidenceFile.case_id == case_id).first()
        assert row is not None
        return str(row.id)


def test_person_record_holds_fir_fields_and_links(client, admin_headers, auditor_headers):
    case_id = _file_case(client)
    try:
        graph = client.get(f"/api/v1/cases/{case_id}/graph", headers=admin_headers)
        assert graph.status_code == 200, graph.text
        nodes = graph.json()["nodes"]
        edges = graph.json()["edges"]
        node_id = str(nodes[0]["id"])
        edge_id = str(edges[0]["id"]) if edges else ""
        payload = {
            "name": "Ravi Mule",
            "role": "mule",
            "aliases": ["R. Mule", "ravi99"],
            "phones": ["9000000042"],
            "upi_ids": ["cashout.receiver@upi"],
            "bank_account": "1234567890",
            "ifsc": "SBIN0001234",
            "pan": "ABCDE1234F",
            "fir_reference": "FIR 45/2026 PS Cyber Cell",
            "notes": "P2P buyer account used for layering",
            "linked_node_ids": [node_id],
            "linked_edge_ids": [edge_id] if edge_id else [],
        }
        # A read-only auditor cannot create records.
        refused = client.post(f"/api/v1/cases/{case_id}/persons", json=payload, headers=auditor_headers)
        assert refused.status_code == 403, refused.text
        created = client.post(f"/api/v1/cases/{case_id}/persons", json=payload, headers=admin_headers)
        assert created.status_code == 200, created.text
        person = created.json()
        assert person["role"] == "mule"
        assert person["aliases"] == ["R. Mule", "ravi99"]
        assert person["ifsc"] == "SBIN0001234"
        assert person["pan"] == "ABCDE1234F"
        assert person["fir_reference"] == "FIR 45/2026 PS Cyber Cell"
        assert person["linked_node_ids"] == [node_id]
        assert person["linked_edge_ids"] == ([edge_id] if edge_id else [])

        listed = client.get(f"/api/v1/cases/{case_id}/persons", headers=admin_headers)
        assert listed.status_code == 200, listed.text
        assert [item["id"] for item in listed.json()["persons"]] == [person["id"]]

        # An unknown graph link is refused, not stored.
        bad = client.post(
            f"/api/v1/cases/{case_id}/persons",
            json={**payload, "name": "Bad Link", "linked_node_ids": ["NO_SUCH_NODE"]},
            headers=admin_headers,
        )
        assert bad.status_code == 400, bad.text
        # Role must be suspect, mule, buyer or exchange.
        bad_role = client.post(f"/api/v1/cases/{case_id}/persons", json={**payload, "role": "wizard"}, headers=admin_headers)
        assert bad_role.status_code == 422, bad_role.text

        # PATCH adds a second link and keeps the old one.
        other_node = str(nodes[1]["id"]) if len(nodes) > 1 else node_id
        patched = client.patch(
            f"/api/v1/cases/{case_id}/persons/{person['id']}",
            json={"linked_node_ids": [node_id, other_node], "notes": "updated"},
            headers=admin_headers,
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["linked_node_ids"] == [node_id, other_node]
        assert patched.json()["notes"] == "updated"
        bad_patch = client.patch(
            f"/api/v1/cases/{case_id}/persons/{person['id']}",
            json={"linked_edge_ids": ["NO_SUCH_EDGE"]},
            headers=admin_headers,
        )
        assert bad_patch.status_code == 400, bad_patch.text
    finally:
        _cleanup(case_id)


def test_cashout_hops_link_victim_to_exchange_and_wallet(client, admin_headers, auditor_headers):
    case_id = _file_case(client)
    try:
        evidence_id = _ingest_for_evidence(client, admin_headers, case_id)
        graph = client.get(f"/api/v1/cases/{case_id}/graph", headers=admin_headers).json()
        node_ids = [str(node["id"]) for node in graph["nodes"]]
        edge_id = str(graph["edges"][0]["id"])
        victim_node = next((nid for nid in node_ids if "VICTIM" in nid.upper()), node_ids[0])
        receiver_node = next((nid for nid in node_ids if nid != victim_node), victim_node)
        wallet_node = next((nid for nid in node_ids if "WALLET" in nid.upper()), receiver_node)

        mule = client.post(
            f"/api/v1/cases/{case_id}/persons",
            json={"name": "P2P Buyer One", "role": "buyer", "linked_node_ids": [receiver_node]},
            headers=admin_headers,
        )
        assert mule.status_code == 200, mule.text
        buyer_id = str(mule.json()["id"])
        exchange = client.post(
            f"/api/v1/cases/{case_id}/persons",
            json={"name": "Exchange Nodal Desk", "role": "exchange", "upi_ids": ["nodal@exchange"]},
            headers=admin_headers,
        )
        assert exchange.status_code == 200, exchange.text
        exchange_id = str(exchange.json()["id"])

        hop1 = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={
                "from_party": "Victim SBI account",
                "to_party": "Receiver UPI",
                "from_node_id": victim_node,
                "to_node_id": receiver_node,
                "amount": 25000,
                "currency": "INR",
                "occurred_at": "2026-12-12T10:00:00+05:30",
                "source_reference": "SBI statement row 12 UTR 432918475612",
                "evidence_id": evidence_id,
            },
            headers=admin_headers,
        )
        assert hop1.status_code == 200, hop1.text
        hop1_id = str(hop1.json()["id"])
        assert hop1.json()["currency"] == "INR"

        # A read-only auditor cannot add a hop.
        refused = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={"from_party": "A", "to_party": "B", "amount": 1, "source_reference": "x"},
            headers=auditor_headers,
        )
        assert refused.status_code == 403, refused.text

        hops = [
            {
                "from_party": "Receiver UPI",
                "to_party": "P2P Buyer One",
                "to_person_id": buyer_id,
                "amount": 24000,
                "occurred_at": "2026-12-12T10:20:00+05:30",
                "source_reference": "UPI txn 202612121020001",
                "previous_hop_id": hop1_id,
            },
            {
                "from_party": "P2P Buyer One",
                "to_party": "Exchange Nodal Desk",
                "from_person_id": buyer_id,
                "to_person_id": exchange_id,
                "amount": 23000,
                "occurred_at": "2026-12-12T10:40:00+05:30",
                "source_reference": "Exchange deposit txn EX-99881",
                "previous_hop_id": "PLACEHOLDER",
            },
        ]
        res2 = client.post(f"/api/v1/cases/{case_id}/cashout-hops", json=hops[0], headers=admin_headers)
        assert res2.status_code == 200, res2.text
        hop2_id = str(res2.json()["id"])
        hops[1]["previous_hop_id"] = hop2_id
        res3 = client.post(f"/api/v1/cases/{case_id}/cashout-hops", json=hops[1], headers=admin_headers)
        assert res3.status_code == 200, res3.text
        hop3_id = str(res3.json()["id"])
        hop4 = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={
                "from_party": "Exchange Nodal Desk",
                "to_party": "Mule wallet",
                "from_person_id": exchange_id,
                "to_node_id": wallet_node,
                "amount": 22000,
                "occurred_at": "2026-12-12T11:00:00+05:30",
                "source_reference": "Withdrawal txn WD-55120",
                "evidence_id": evidence_id,
                "previous_hop_id": hop3_id,
            },
            headers=admin_headers,
        )
        assert hop4.status_code == 200, hop4.text

        trail = client.get(f"/api/v1/cases/{case_id}/cashout-hops", headers=admin_headers)
        assert trail.status_code == 200, trail.text
        body = trail.json()
        assert body["hop_count"] == 4
        assert body["chain_linked"] is True
        assert body["breaks"] == []
        assert [hop["source_reference"] for hop in body["hops"]] == [
            "SBI statement row 12 UTR 432918475612",
            "UPI txn 202612121020001",
            "Exchange deposit txn EX-99881",
            "Withdrawal txn WD-55120",
        ]
        assert body["totals_by_currency"] == {"INR": 94000.0}
        assert body["hops"][0]["evidence_id"] == evidence_id
        assert body["hops"][0]["from_node_id"] == victim_node
        assert body["hops"][3]["to_node_id"] == wallet_node
        assert body["hops"][2]["to_person_id"] == exchange_id
        assert edge_id

        # Bad links and amounts are refused.
        for bad in (
            {"from_party": "A", "to_party": "B", "amount": 0, "source_reference": "x"},
            {"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "x", "previous_hop_id": "UNKNOWN"},
            {"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "x", "evidence_id": "UNKNOWN"},
            {"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "x", "from_node_id": "NO_SUCH_NODE"},
            {"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "x", "to_person_id": "NO_SUCH_PERSON"},
        ):
            rejected = client.post(f"/api/v1/cases/{case_id}/cashout-hops", json=bad, headers=admin_headers)
            assert rejected.status_code in (400, 404, 422), (bad, rejected.status_code, rejected.text)
        # Every write left an audit row naming the action.
        audit = client.get(f"/api/v1/cases/{case_id}/audit", headers=admin_headers).json()
        actions = [row["action"] for row in audit]
        assert "PERSON_CREATED" in actions
        assert "CASHOUT_HOP_CREATED" in actions
    finally:
        _cleanup(case_id)


def test_trail_order_reports_gaps_forks_and_cycles():
    hops = [
        {
            "id": "h2",
            "from_party": "B",
            "to_party": "C",
            "amount": 80,
            "currency": "INR",
            "previous_hop_id": "h1",
            "occurred_at": "2026-01-02",
        },
        {
            "id": "h1",
            "from_party": "A",
            "to_party": "B",
            "amount": 100,
            "currency": "INR",
            "previous_hop_id": None,
            "occurred_at": "2026-01-01",
        },
        {
            "id": "h3",
            "from_party": "C",
            "to_party": "D",
            "amount": 70,
            "currency": "INR",
            "previous_hop_id": "h2",
            "occurred_at": "2026-01-03",
        },
    ]
    trail = trace_cashout_hops(hops)
    assert [hop["id"] for hop in trail["hops"]] == ["h1", "h2", "h3"]
    assert trail["chain_linked"] is True
    assert trail["totals_by_currency"] == {"INR": 250.0}
    assert trail["breaks"] == []

    missing = trace_cashout_hops([{"id": "x", "amount": 5, "currency": "INR", "previous_hop_id": "gone"}])
    assert missing["chain_linked"] is False
    assert "not found" in missing["breaks"][0]["reason"]
    assert missing["hops"][0]["id"] == "x"

    fork = trace_cashout_hops(
        [
            {"id": "a", "amount": 1, "currency": "INR", "previous_hop_id": None},
            {"id": "b", "amount": 1, "currency": "INR", "previous_hop_id": "a"},
            {"id": "c", "amount": 1, "currency": "INR", "previous_hop_id": "a"},
        ]
    )
    assert fork["chain_linked"] is False
    assert any("more than one next hop" in item["reason"] for item in fork["breaks"])
    assert fork["hop_count"] == 3

    cycle = trace_cashout_hops(
        [
            {"id": "a", "amount": 1, "currency": "INR", "previous_hop_id": "b"},
            {"id": "b", "amount": 1, "currency": "INR", "previous_hop_id": "a"},
        ]
    )
    assert cycle["chain_linked"] is False
    assert any("cycle" in item["reason"] for item in cycle["breaks"])
    assert cycle["hop_count"] == 2


def test_hop_update_delete_and_person_delete(client, admin_headers, auditor_headers):
    case_id = _file_case(client)
    try:
        person = client.post(
            f"/api/v1/cases/{case_id}/persons",
            json={"name": "Temp Mule", "role": "mule", "notes": "to clear"},
            headers=admin_headers,
        )
        assert person.status_code == 200, person.text
        person_id = str(person.json()["id"])
        hop1 = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={"from_party": "A", "to_party": "B", "amount": 1000, "source_reference": "row 1"},
            headers=admin_headers,
        )
        assert hop1.status_code == 200, hop1.text
        hop1_id = str(hop1.json()["id"])
        hop2 = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={
                "from_party": "B",
                "to_party": "C",
                "amount": 900,
                "occurred_at": "2026-12-12T10:00:00+05:30",
                "source_reference": "row 2",
                "previous_hop_id": hop1_id,
            },
            headers=admin_headers,
        )
        assert hop2.status_code == 200, hop2.text
        hop2_id = str(hop2.json()["id"])

        # Read-only staff cannot update or delete money-trail records.
        assert (
            client.patch(f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}", json={"amount": 5}, headers=auditor_headers).status_code == 403
        )
        assert client.delete(f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}", headers=auditor_headers).status_code == 403
        assert client.delete(f"/api/v1/cases/{case_id}/persons/{person_id}", headers=auditor_headers).status_code == 403

        # PATCH changes fields, clears a nullable field and links a person.
        patched = client.patch(
            f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}",
            json={"amount": 800, "occurred_at": None, "to_party": "C updated", "currency": "usd", "to_person_id": person_id},
            headers=admin_headers,
        )
        assert patched.status_code == 200, patched.text
        body = patched.json()
        assert body["amount"] == 800
        assert body["occurred_at"] is None
        assert body["to_party"] == "C updated"
        assert body["currency"] == "USD"
        assert body["to_person_id"] == person_id
        assert body["previous_hop_id"] == hop1_id

        # Bad values are refused and leave the row unchanged.
        assert client.patch(f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}", json={"amount": 0}, headers=admin_headers).status_code == 422
        assert (
            client.patch(f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}", json={"amount": None}, headers=admin_headers).status_code == 400
        )
        assert (
            client.patch(
                f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}", json={"previous_hop_id": hop2_id}, headers=admin_headers
            ).status_code
            == 400
        )
        assert client.patch(f"/api/v1/cases/{case_id}/cashout-hops/UNKNOWN", json={"amount": 5}, headers=admin_headers).status_code == 404

        # A person linked to a hop cannot be deleted until the link is cleared.
        blocked = client.delete(f"/api/v1/cases/{case_id}/persons/{person_id}", headers=admin_headers)
        assert blocked.status_code == 400, blocked.text
        assert "linked to a cash-out hop" in blocked.json()["detail"]
        cleared = client.patch(f"/api/v1/cases/{case_id}/cashout-hops/{hop2_id}", json={"to_person_id": None}, headers=admin_headers)
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["to_person_id"] is None

        # PATCH person can clear an optional text field.
        cleared_notes = client.patch(f"/api/v1/cases/{case_id}/persons/{person_id}", json={"notes": None}, headers=admin_headers)
        assert cleared_notes.status_code == 200, cleared_notes.text
        assert cleared_notes.json()["notes"] is None
        deleted_person = client.delete(f"/api/v1/cases/{case_id}/persons/{person_id}", headers=admin_headers)
        assert deleted_person.status_code == 200, deleted_person.text
        assert deleted_person.json()["deleted"] is True
        assert client.get(f"/api/v1/cases/{case_id}/persons", headers=admin_headers).json()["persons"] == []
        assert client.delete(f"/api/v1/cases/{case_id}/persons/{person_id}", headers=admin_headers).status_code == 404

        # Deleting the first hop leaves the second hop as a named chain break.
        deleted_hop = client.delete(f"/api/v1/cases/{case_id}/cashout-hops/{hop1_id}", headers=admin_headers)
        assert deleted_hop.status_code == 200, deleted_hop.text
        trail = client.get(f"/api/v1/cases/{case_id}/cashout-hops", headers=admin_headers).json()
        assert trail["hop_count"] == 1
        assert trail["chain_linked"] is False
        assert trail["breaks"][0]["hop_id"] == hop2_id
        assert client.delete(f"/api/v1/cases/{case_id}/cashout-hops/{hop1_id}", headers=admin_headers).status_code == 404

        actions = [row["action"] for row in client.get(f"/api/v1/cases/{case_id}/audit", headers=admin_headers).json()]
        assert "CASHOUT_HOP_UPDATED" in actions
        assert "CASHOUT_HOP_DELETED" in actions
        assert "PERSON_DELETED" in actions
    finally:
        _cleanup(case_id)


def test_person_record_is_only_a_supportive_signal():
    from app.case_intel import analyze_case, score_wallet

    case = {
        "case_id": "GENERIC-CASE-1",
        "nodes": [
            {"id": "V", "type": "BankAccount", "label": "Victim", "metadata": {"role": "victim"}},
            {"id": "W1", "type": "CryptoWallet", "label": "Wallet One", "risk_tier": "UNSCORED"},
        ],
        "edges": [
            {"id": "e1", "source": "V", "target": "W1", "amount": 1000, "asset": "INR", "timestamp": "2026-01-01T10:00:00Z"},
        ],
    }
    base = score_wallet(case, "W1")
    assert base["overall_score"] == 0
    assert base["risk_level"] == "LOW"

    exchange_person = [{"name": "Some Exchange", "role": "exchange", "linked_node_ids": ["W1"]}]
    assert score_wallet(case, "W1", persons=exchange_person)["overall_score"] == base["overall_score"]

    # Another case id, name and asset: the rule depends on the link, not the case.
    mule_person = [{"name": "Accused Two", "role": "mule", "linked_node_ids": ["W1"]}]
    linked = score_wallet(case, "W1", persons=mule_person)
    assert linked["overall_score"] == 5
    assert linked["risk_level"] == "LOW"
    assert linked["score_breakdown"]["person_link"] == 5
    assert linked["rule_points"][0]["rule"] == "Linked to named person"
    assert "Accused Two" in linked["rule_points"][0]["description"]
    # Supportive only: +5 cannot reach the ELEVATED band of 20 by itself.
    assert linked["overall_score"] < 20

    analyzed = analyze_case(case, persons=mule_person)
    assert analyzed["risk_tier"] == "LOW"
    assert analyzed["risk_score"] == 5
    assert any(reason["rule"] == "Worst-wallet rule score" for reason in analyzed["risk_reasons"])


def test_fork_branches_are_ordered_and_never_called_a_cycle():
    """A second branch after a fork is a fork, not a cycle in the trail."""
    hops = [
        {"id": "a", "amount": 1, "currency": "INR", "previous_hop_id": None},
        {"id": "b", "amount": 1, "currency": "INR", "previous_hop_id": "a"},
        {"id": "c", "amount": 1, "currency": "INR", "previous_hop_id": "a"},
        {"id": "d", "amount": 1, "currency": "INR", "previous_hop_id": "c"},
    ]
    trail = trace_cashout_hops(hops)
    assert [hop["id"] for hop in trail["hops"]] == ["a", "b", "c", "d"]
    assert trail["chain_linked"] is False
    assert trail["hop_count"] == 4
    assert any(item["hop_id"] == "a" and "more than one next hop" in item["reason"] for item in trail["breaks"])
    assert all("cycle" not in item["reason"] for item in trail["breaks"]), trail["breaks"]


def test_blank_required_person_and_hop_fields_are_refused(client, admin_headers):
    """Whitespace-only required fields are refused instead of stored blank."""
    case_id = _file_case(client)
    try:
        blank_person = client.post(f"/api/v1/cases/{case_id}/persons", json={"name": "   ", "role": "suspect"}, headers=admin_headers)
        assert blank_person.status_code == 400, blank_person.text

        for bad in (
            {"from_party": "  ", "to_party": "B", "amount": 10, "source_reference": "x"},
            {"from_party": "A", "to_party": "  ", "amount": 10, "source_reference": "x"},
            {"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "  "},
            {"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "x", "currency": "  "},
        ):
            hop = client.post(f"/api/v1/cases/{case_id}/cashout-hops", json=bad, headers=admin_headers)
            assert hop.status_code == 400, (bad, hop.text)

        created = client.post(
            f"/api/v1/cases/{case_id}/cashout-hops",
            json={"from_party": "A", "to_party": "B", "amount": 10, "source_reference": "ref-1"},
            headers=admin_headers,
        )
        assert created.status_code == 200, created.text
        hop_id = created.json()["id"]
        for patch in ({"from_party": " "}, {"to_party": " "}, {"source_reference": " "}, {"currency": " "}):
            patched = client.patch(f"/api/v1/cases/{case_id}/cashout-hops/{hop_id}", json=patch, headers=admin_headers)
            assert patched.status_code == 400, (patch, patched.text)
    finally:
        _cleanup(case_id)
