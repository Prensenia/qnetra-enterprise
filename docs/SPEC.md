# Q-Netra — Specification

What the product does, as the code at `main` `25a1b4c` shows it, plus the `0018_demo_test_rows` clean-up. Design source of truth
together with `docs/ARCHITECTURE.md`. Anything not confirmed in the code is marked
"(unconfirmed)".

## 1. Purpose

Q-Netra is an assistive cyber-fraud triage and court-stage evidence suite for Indian
police cyber cells and bank fraud desks. It has two halves:

- **Citizen side (Q-Sahayak):** a victim files a complaint in minutes, gets a case id and a
  hashed receipt, and attaches evidence. In the first hour Q-Netra locks evidence, routes to
  1930/NCRP and drafts the bank notice. Fund-flow beyond the first hop, mule risk scoring and
  dilution depend on the bank's Section 94 reply and its timeline.
- **Officer side:** a triage queue, a fund-flow graph, a risk panel, a proportional
  dilution calculator (method `proportional_dilution_v1`, named on every output and the
  dossier), a Section 94 BNSS notice and a Section 63(4) BSA dossier.

1930/CFCFRMS already routes a first-hop hold to bank nodal officers; the Golden-Hour timer
is a reminder to call, not a new freeze mechanism. The lead value is the court-stage pack:
Section 63(4) dossier, chain of custody and defensible taint math; speed is secondary.
Uploaded victim statements and claimed amounts are marked **claimed by victim** until
verified against a bank-signed document or the bank reply; hashing proves the file did not
change after upload, not that its contents are true. Crypto tracing is live, not yet proven
on a real case.

Every officer output carries the disclaimer: "This is an analytical lead, not a final
finding of guilt. Output generated requires independent verification under Section 94
BNSS 2023."

## 2. Frontend modules

| route | file | what it does |
|---|---|---|
| `/` | `app/page.jsx` | entry screen; routes to login or the citizen flow |
| `/login` | `app/login/page.jsx` | staff and citizen sign-in; role decides the landing screen; signs in through a Render cold start (90 s timeout, waking hint after 4 s); one LIVE/DEMO switch; in DEMO mode demo buttons show when `/api/demo-login` GET reports `enabled: true` |
| `/register` | `app/register/page.jsx` | citizen self-registration only; staff accounts are made by an admin |
| `/citizen/helpdesk` | `app/citizen/helpdesk/page.jsx` | Q-Sahayak triage: narrative, form, AI helper, file attach, submit |
| `/citizen/case-submitted/[caseId]` | same folder | acknowledgement receipt: case id, evidence id, server digest, next steps |
| `/citizen/my-cases` | `app/citizen/my-cases/page.jsx` | the signed-in citizen's own complaints |
| `/officer/dashboard` | `app/officer/dashboard/page.jsx` | KPI cards, case queue, audit ledger, ingest actions |
| `/officer/investigate/[caseId]` | `app/officer/investigate/[caseId]/page.jsx` | 3-pane workspace: case rail, graph, inspector; Graph and Money trail tabs (person records and cash-out trail with inline add, edit and confirmed delete; scam pattern matches; per-asset totals) |
| `/officer/cases/[caseId]/dispatch` | `app/officer/cases/[caseId]/dispatch/page.jsx` | build and send the Section 94 notice to the case addressees |
| `/officer/tools` | `app/officer/tools/page.jsx` | multi-bank CSV normaliser and dilution calculator |
| `/officer/vasp-directory` | `app/officer/vasp-directory/page.jsx` | VASP directory and nodal desk details |
| `/officer/settings/api-keys` | `app/officer/settings/api-keys/page.jsx` | admin-only: create and revoke API keys |
| `/dashboard`, `/settings/api-keys`, `/vasp-directory`, `/investigate/[caseId]` | `app/...` | older paths, kept as redirects or aliases |
| `/api/q-sahayak` | `app/api/q-sahayak/route.js` | Next route handler used by `QSahayakBot.jsx`; on-device by default, remote model only when `NEXT_PUBLIC_QSAHAYAK_REMOTE=1` |
| `/api/demo-login` | `app/api/demo-login/route.js` | `GET` reports `{enabled}` from the API runtime switch; `POST` rate limits and forwards the demo email to the API demo route |

Shared shell and parts: `components/AppShell.jsx`, `CitizenShell.jsx`, `CommandBar.jsx`,
`NavRail.jsx`, `GoldenHourBanner.jsx`, `QSahayakBot.jsx`, `Narrator.jsx`, and
`components/organs/` (graph canvas, risk drawer, audit table, timeline, dilution calculator,
search bar, co-pilot).

The frontend is JavaScript with `checkJs: true` and `strict: true`. The API client is `lib/api.js`; session
storage is `lib/session.js` (per tab, so two roles can be open at once).

## 3. Backend API

Prefixes come from the routers in `backend/app/routers/`. All private routes need
`Authorization: Bearer <jwt>`; ingest also accepts `X-API-Key`.

| method and path | router | access | purpose |
|---|---|---|---|
| `POST /api/v1/auth/register` | `auth.py` | public | citizen sign-up |
| `POST /api/v1/auth/login` | `auth.py` | public, throttled | JWT + role |
| `GET /api/v1/auth/demo-mode` | `auth.py` | public | `{enabled}` from the runtime switch in `runtime_settings` (default on) |
| `PUT /api/v1/auth/demo-mode` | `auth.py` | admin | set the runtime demo switch; writes an audit row |
| `POST /api/v1/auth/demo-login` | `auth.py` | public, throttled | mock demo accounts only while demo mode is on; refuses real staff/admin accounts |
| `POST /api/auth/login`, `/api/auth/register` | `main.py` | public | legacy aliases |
| `GET /health` | `health.py` | public | Postgres state, graph state; no raw driver error |
| `GET /api/v1/dashboard/summary` | `dashboard.py` | staff | KPIs (`traced_totals` per asset), cluster count, bridge queue with per-case `totals` |
| `GET /api/v1/dashboard/access-report` | `dashboard.py` | staff | access and audit report |
| `GET /api/v1/cases/{case_id}/graph` | `cases.py` | staff or case owner | nodes, edges and per-asset `totals` of one case |
| `GET /api/v1/cases/{case_id}/graph/analytics` | `cases.py` | staff or case owner | computed graph intelligence: clusters, betweenness centrality, choke point + risk, shortest cash-out path, patterns and `scam_patterns`; audits `READ_GRAPH_INTEL` |
| `GET /api/v1/cases/{case_id}/audit` | `cases.py` | staff | audit rows, capped page |
| `GET /api/v1/cases/{case_id}/audit-trail` | `cases.py` | staff | server chain + evidence rows |
| `GET /api/v1/vasp/directory` | `vasp.py` | staff | VASP list; the VASP screen shows an error with Retry when this fails, no bundled copy |
| `GET /api/v1/cases/{case_id}/evidence/{evidence_id}/download` | `cases.py` | staff (unit scope) or case owner | re-hash check; 409 on mismatch; audits `EVIDENCE_DOWNLOAD` |
| `GET /api/v1/cases/{case_id}/correlations` | `cases.py` | staff | cross-case links |
| `GET /api/v1/cases/{case_id}/persons` | `cashout.py` | staff | person/suspect records of one case: FIR fields, bank/UPI/PAN, wallet and transaction links |
| `POST /api/v1/cases/{case_id}/persons` | `cashout.py` | writer | create a person record; links must exist in the case graph |
| `PATCH /api/v1/cases/{case_id}/persons/{person_id}` | `cashout.py` | writer | update a person record or add wallet/account/transaction links; null clears an optional field |
| `DELETE /api/v1/cases/{case_id}/persons/{person_id}` | `cashout.py` | writer | delete a person record that no cash-out hop points at; audits `PERSON_DELETED` |
| `POST /api/v1/cases/{case_id}/cashout-hops` | `cashout.py` | writer | add one fiat cash-out hop with amount, currency, date, source reference and links |
| `GET /api/v1/cases/{case_id}/cashout-hops` | `cashout.py` | staff | full fiat trail from victim to cash-out, with chain breaks and totals by currency |
| `PATCH /api/v1/cases/{case_id}/cashout-hops/{hop_id}` | `cashout.py` | writer | update a fiat hop, its amount, its links or its previous hop; audits `CASHOUT_HOP_UPDATED` |
| `DELETE /api/v1/cases/{case_id}/cashout-hops/{hop_id}` | `cashout.py` | writer | delete one hop; later hops that named it now show a break; audits `CASHOUT_HOP_DELETED` |
| `POST /api/v1/cases/{case_id}/generate-notice` | `cases.py` | writer | Section 94 notice text |
| `POST /api/report/sec63-pdf` | `reporting.py` | writer | Section 63(4) dossier PDF |
| `POST /api/v1/report/sec63-pdf` | `reporting.py` | writer | same route, hidden alias |
| `POST /api/v1/citizen/cases` | `citizen.py` | public, 5/hour per IP | file a complaint; a citizen bearer records `created_by_email`; returns `upload_token` and `receipt_token` |
| `GET /api/v1/citizen/cases` | `citizen.py` | signed in | citizen sees own; staff see the queue |
| `GET /api/v1/citizen/cases/{case_id}` | `citizen.py` | owner, receipt token or staff | one complaint for the receipt, with its evidence metadata |
| `POST /api/v1/citizen/cases/{case_id}/evidence` | `citizen.py` | upload token or signed in | multipart evidence, SHA-256 checked; receipt carries the evidence `id` |
| `POST /api/v1/citizen/ai-helper` | `citizen.py` | public | helper reply; LLM if a key is set, else rules |
| `POST /api/v1/ingest/batch` | `ingest.py` | writer or API key | CSV batch into a case; accepts the `status` column and stores it on each edge |
| `POST /api/v1/ingest/webhook` | `ingest.py` | writer or API key | one hop from a bank or exchange system, with optional `status` |
| `GET /api/hops/{wallet_id}` | `forensics.py` | staff | graph hops; Neo4j if enabled, else case/fallback data |
| `GET /api/risk/{wallet_id}` | `forensics.py` | staff | explainable rule score from the stored case graph (`case_graph_rules`): mixer +20, critical/sanctioned cluster +20, bridge +15, rapid fan-out +15, with rule points |
| `POST /api/dilution/calculate` | `forensics.py` | staff | proportional dilution over hops |
| `GET /api/v1/onchain/enrich/{address}` | `onchain.py` | staff | on-chain lookup; "unavailable" without a key |
| `GET /api/v1/onchain/address/{address}/transfers` | `onchain.py` | staff | normalized transfers; Ethplorer public (ETH) and TronGrid public with Tronscan backup (TRON) work without a key; Bitquery needs a key. Crypto tracing is live, not yet proven on a real case |
| `POST /api/v1/analyze/{case_id}` | `analyze.py` | staff | deterministic case analysis (`case_intel.analyze_case`) |
| `POST /api/v1/officer/ai-agent/{case_id}` | `officer.py` | staff | deterministic pre-solve for the expert: patterns, risk, choke point, readable cross-case overlaps, suggested action; returns `engine` and `ai_used=false`; audits `AGENT_ANALYSIS` |
| `GET /api/v1/vasp/directory` | `vasp.py` | staff | VASP list |
| `GET /api/v1/settings/api-keys` | `settings.py` | admin | key list (prefix only) |
| `POST /api/v1/settings/api-keys` | `settings.py` | admin | create a key, shown once |

### Ingest CSV columns

`POST /api/v1/ingest/batch` accepts CSV or XLSX. Row 1 holds the header names;
known bank headers (SBI, HDFC, ICICI, Axis, PNB) map to these names
automatically.

| column | required | meaning |
|---|---|---|
| `source_id` (or `source`) | yes | sending account, UPI ID or wallet |
| `target_id` (or `target`) | yes | receiving account, UPI ID or wallet |
| `amount` | yes | positive finite number in the row's asset |
| `source_type` | no | node type of the source; default `BankAccount` |
| `target_type` | no | node type of the target; default `UPI` |
| `asset` | no | asset of the amount; default `INR` |
| `timestamp` | no | date and time of the transfer |
| `utr` (also `utr_reference`, `transaction_reference`) | no | transaction reference; a row with one is `confirmed`, else `alleged` |
| `status` | no | transfer status, for example `success`, `failed`, `pending`; stored on the edge as `status` |

Each imported node stores the amount as `amount`, `asset` and `decimals`
(`INR` 2, `USDT` 6; an unknown asset gets `null`). Each edge stores `amount`,
`asset`, `decimals` and `status`. Case totals are stored per asset under
`totals`, for example `{"INR": {"amount": 1000, "decimals": 2}}`. The webhook
body accepts the same `status` value.

## 4. Data

### Postgres 16

Schema is owned by Alembic (`backend/alembic/versions`), applied on boot under
`pg_advisory_lock(732405112)`.

| table | key | content |
|---|---|---|
| `users` | `email` | PBKDF2 password hash, role, name, badge, agency, `is_demo` |
| `cases` | `case_id` | the whole case document as JSON text: title, complainant, `nodes` with `amount` + `asset` + `decimals`, `edges` with `decimals` + `status`, per-asset `totals`, status; `is_demo` marks demo/test rows |
| `audit_logs` | `id` | one hash-chained row: case, actor, role, client IP, action, details, UTC time, `payload_sha256`, `prev_hash` |
| `evidence_files` | `id` | case, filename, type, `client_sha256`, `server_sha256`, blob path, size, uploader, time |
| `generated_reports` | `report_id` | one immutable row per Section 63 dossier export, with the PDF digest |
| `api_keys` | `id` | name, `sha256(key)`, created, revoked. The raw key is never stored |
| `notes` | `case_id` | analyst notes |
| `case_persons` | `id` | person/suspect/mule/buyer/exchange records per case: name, aliases, phones, UPI IDs, bank account, IFSC, PAN, FIR reference, notes, linked graph node and edge ids |
| `cashout_hops` | `id` | fiat-side hop per case: from/to party, amount + currency, date, source reference, evidence and person/node links, `previous_hop_id` chain |
| sequence `qnetra_case_seq` | — | case numbers, start 102 |

Case documents live in Postgres (`cases` table) and every route reads them from the
database. One writer at a time per case goes through `locked_case`; the database is
the source of truth for all workers.

### Neo4j 5.15 (optional)

`docker-compose.yml` runs Neo4j 5.15-community. The backend uses it only for graph hops in
`forensics.py` (`GET /api/hops/{wallet_id}`) and only when `QNETRA_USE_NEO4J` is on. It is
off in the deployed pilot. `backend/seed_neo4j.py` loads the demo graph when
`QNETRA_SEED_NEO4J=1`. There is no `backend/app/neo4j_client.py` at `25a1b4c`, although
`docs/PROJECT_STATE.md` names one: stale doc line, not code.

### Evidence store

Blobs go to `EVIDENCE_DIR` (default `backend/evidence_store`, `/data/evidence` on Fly),
named by the SHA-256 of the bytes. The row keeps both the client hash and the server hash.
The blob is re-hashed at export. Hashing proves integrity after upload, not that a victim
statement or claimed amount is genuine; those stay **claimed by victim** until verified
against a bank-signed document or the bank reply.

## 5. Seeded screens and demo data

Seeded cases: `CYB-2026-089` (UPI-to-USDT mule syndicate), `CYB-2026-094` (cross-border
peel chain), `CYB-2026-101` (HDFC-to-CoinDCX citizen packet), `CP-CYBER-2026-001` (SBI to
WazirX jury demo case).

Seeded accounts: `admin@cybernautics.in` (Lead Investigator), `auditor@cybernautics.in`
(Auditor), `victim.demo@citizen.in` (Citizen). Passwords are in `README.md`; rotate them
before any real deploy.

There is no offline demo path and no client-side stand-in record. Every screen shows the
real error and a retry when the API fails. Demo sign-in works in DEMO mode when the server
reports demo mode on (`DEMO_LOGIN_ENABLED=1`, non-production, or an explicit
`runtime_settings` switch row; production with no row defaults to off). The API demo route
accepts only the three mock accounts
(`victim.demo@citizen.in`, `demo.officer@demo.qnetra.in`, `demo.auditor@demo.qnetra.in`);
real staff/admin accounts keep using the real login path. A demo session reads `is_demo`
rows only (never a real complaint) and is refused with 403 on every write route. An
operator turns the runtime
switch on with `PUT /api/v1/auth/demo-mode` body `{"enabled": true}` (admin token);
`GET /api/v1/auth/demo-mode` is public. Demo/test rows on live are marked `is_demo = true`
by migration `0018_demo_test_rows` (`mock.*` users, the three demo accounts, cases
`CYB-2026-102` to `CYB-2026-116`); no row is deleted. Real sessions never see those rows in
the queue or case detail. The `SANDBOX DATASET` chip starts
off, turns on when the login switch is set to DEMO or a real API call finds the backend
unreachable, and turns off again on the first successful API response (`qnetra:backend-live`).

## 6. Demo and live split

- `D:\Q-Netra` — the working copy, branch `main`, the demo and pilot build. Vercel deploys
  `frontend/` from this repository.
- Branches `live/backend`, `live/frontend` and `live/auditor` exist locally. They are the
  split for a live deployment. They are not merged into `main` and their exact contents were
  not checked.
- `D:\Q-Netra-Live` — a separate folder with `backend/`, `frontend/`, `auditor/`, `docs/`
  and `README.md`. The folder has no `.git` of its own. Its contents were not checked
  (unconfirmed).
- `D:\Q-Netra-Base` — an older copy, no `.git` (unconfirmed).

Do not mix the two: a change for the demo goes on `main`; a live change goes on its `live/*`
branch and is deployed separately.

## 7. Known gaps in the code (confirmed at `25a1b4c`)

- Frontend tests run with `npm test` (vitest); 95 tests across 24 files at the current HEAD.
- Neo4j is optional, so graph screens read the case document by default.
- The login throttle is per process, so it holds only while one API machine runs.
