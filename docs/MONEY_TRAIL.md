# Money trail: victim bank/UPI to cash-out

This note shows the full money trail the way an investigator reads it, from the
victim's bank or UPI payment to the last exchange deposit or crypto wallet.
It describes the records added in migration `0019_cashout_trail` and the routes
in `backend/app/routers/cashout.py`.

## 1. The flow in one picture

```
Victim bank account / UPI
        │  hop 1: bank transfer or UPI payment (UTR, statement row)
        ▼
Receiving bank account / UPI ID              ── maybe a mule or a P2P buyer
        │  hop 2: transfer to P2P buyer / mule
        ▼
P2P buyer or mule (person record)             ── role: buyer, mule, suspect
        │  hop 3: deposit to exchange
        ▼
Exchange nodal account / person record        ── role: exchange
        │  hop 4: withdrawal to crypto wallet
        ▼
Exchange deposit node / crypto wallet node    ── linked graph node in the case
        │
        ▼
On-chain edges already in the case graph (existing tracing and risk scoring)
```

Each hop is one row in `cashout_hops`. Each hop follows the hop named by
`previous_hop_id`, so the chain from the victim to the wallet stays linked end
to end.

## 2. Person record (`case_persons`)

One row holds a person or entity named in the case:

| field | meaning |
|---|---|
| `name`, `role` | name; role is `suspect`, `mule`, `buyer` or `exchange` |
| `aliases`, `phones`, `upi_ids` | lists of known aliases, phone numbers and UPI IDs |
| `bank_account`, `ifsc`, `pan` | bank account number, IFSC and PAN |
| `fir_reference`, `notes` | FIR or complaint reference and investigator notes |
| `linked_node_ids` | ids of wallets or accounts in the case graph |
| `linked_edge_ids` | ids of transactions (edges) in the case graph |

Links are checked against the case graph: a node id or edge id that is not in
that case is refused with HTTP 400, so a record cannot point at a made-up
wallet.

## 3. Cash-out hop record (`cashout_hops`)

One row is one fiat-side transfer:

| field | meaning |
|---|---|
| `from_party`, `to_party` | names shown on the trail, for example "Victim SBI account" or "Receiver UPI" |
| `from_node_id`, `to_node_id` | optional link to a graph node in the same case |
| `from_person_id`, `to_person_id` | optional link to a `case_persons` row in the same case |
| `amount`, `currency` | one amount with one unit; default currency is `INR` |
| `occurred_at` | date and time of the transfer |
| `source_reference` | statement row, UTR or transaction id the hop came from |
| `evidence_id` | optional link to an `evidence_files` exhibit of the same case |
| `previous_hop_id` | the hop before this one; links the trail end to end |

No statement row, UTR or transaction id means no hop: `source_reference` is
required. The hop does not write to the case graph totals; its own amount
keeps its own currency label. Hop amounts and any victim-declared total are
**claimed by victim** (or by the uploading source) until verified against a
bank-signed document or the bank's Section 94 reply; the UI and the dossier say so.

## 4. API routes

All routes need a staff bearer token; create and update need a writer role
(not an auditor or a demo account).

| method and path | purpose |
|---|---|
| `GET /api/v1/cases/{case_id}/persons` | list the person records of a case |
| `POST /api/v1/cases/{case_id}/persons` | create a person record with FIR fields and graph links |
| `PATCH /api/v1/cases/{case_id}/persons/{person_id}` | update a person record, add links, or clear an optional field with null |
| `DELETE /api/v1/cases/{case_id}/persons/{person_id}` | delete a person record that no hop points at |
| `POST /api/v1/cases/{case_id}/cashout-hops` | add one fiat-side hop |
| `GET /api/v1/cases/{case_id}/cashout-hops` | the full trail, ordered from victim to cash-out |
| `PATCH /api/v1/cases/{case_id}/cashout-hops/{hop_id}` | update a hop, its amount, its links or its previous hop |
| `DELETE /api/v1/cases/{case_id}/cashout-hops/{hop_id}` | delete one hop; a later hop that named it now shows a break |

The trail answer has `hops`, `hop_count`, `chain_linked`, `breaks` and
`totals_by_currency`. A missing previous hop, a fork (two hops naming the same
previous), a self-link or a cycle sets `chain_linked` to false and is named in
`breaks`; no hop is hidden.

Example:

```json
{
  "from_party": "Victim SBI account",
  "to_party": "Receiver UPI",
  "from_node_id": "VICTIM",
  "to_node_id": "SUSPECT_UPI",
  "amount": 25000,
  "currency": "INR",
  "occurred_at": "2026-12-12T10:00:00+05:30",
  "source_reference": "SBI statement row 12 UTR 432918475612",
  "evidence_id": "<evidence row id of this case>"
}
```

Every write adds an audit row (`PERSON_CREATED`, `PERSON_UPDATED`,
`PERSON_DELETED`, `CASHOUT_HOP_CREATED`, `CASHOUT_HOP_UPDATED`,
`CASHOUT_HOP_DELETED`) in the same transaction as the record. A person record
that a hop links to cannot be deleted until the link is cleared.

## 5. How records touch risk scoring

Risk scoring stays scale-free and uses no case name, address or amount. A
person record adds one supportive rule only: if a wallet is linked by
`linked_node_ids` to a person with role `suspect`, `mule` or `buyer`,
`score_wallet` adds +5 under `person_link` ("Linked to named person"). An
`exchange` person adds nothing. +5 alone cannot reach the ELEVATED band of 20,
so the record supports the graph evidence and never decides the tier. Detail:
`docs/RISK_SCORING.md`.

## 6. What is still open

- Unit mismatch closed: graph nodes now store one `amount` with `asset` and
  `decimals`, case totals are per asset under `totals`, and graph edges store
  `status` from the CSV `status` column (migration `0020_amount_units_status`).
  Hop records keep their own amount and currency.
- The Money trail tab of `/officer/investigate/[caseId]` now lists, adds,
  edits and deletes these records, and refreshes the trail and case totals after
  a save. At mobile width the records show as stacked cards instead of a
  side-scrolling table.
- A hop does not automatically create a graph edge. Link the hop to the graph
  with `from_node_id` / `to_node_id` and attach the statement exhibit with
  `evidence_id`.
