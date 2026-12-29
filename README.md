# Q-Netra — Project Violet Milk

**Assistive Cyber-Fraud Triage & Fiat-to-Crypto Forensics for India**

`VBYLD 2027 · Assistive Technology Track` · `BSA 2023 Sec 63(4)` · `Live: Render API + Vercel, DB on Neon (Singapore)`

| | |
|---|---|
| **Live prototype** | https://qnetra-enterprise.vercel.app |
| **Pitch deck (PowerPoint)** | [`docs/Q-Netra_VBYLD_Pitch_Deck.pptx`](docs/Q-Netra_VBYLD_Pitch_Deck.pptx) |
| **Pitch deck (HTML, present in the browser)** | [`docs/pitch-deck.html`](docs/pitch-deck.html) — ←/→ to move, Ctrl/Cmd+P for a landscape PDF |
| **Pitch deck (PDF, 6 slides, A4 landscape)** | [`docs/Q-Netra_VBYLD_Pitch_Deck.pdf`](docs/Q-Netra_VBYLD_Pitch_Deck.pdf) — opens on any phone or locked-down laptop, no PowerPoint needed |
| **Sample statement CSV** | [`docs/Demo_SBI_CyberFraud_Statement.csv`](docs/Demo_SBI_CyberFraud_Statement.csv) |
| **Founder** | Pranshu Joshi, Cybernautics |

Q-Netra bridges the "fiat-to-crypto cliff" — the point where CFCFRMS INR tracing stops and USDT/TRON/ETH laundering begins. In the first hour it locks the evidence, routes the complaint to 1930/NCRP and drafts the bank notice. Fund-flow beyond the first hop, mule risk scoring and dilution depend on the bank's Section 94 reply and its timeline.

---

## Two pillars

### Pillar 1 · Q-Sahayak — assistive citizen triage
- **Bilingual voice dictation + speech read-out** in six Indian languages (`en`, `hi`, `pa`, `ta`, `te`, `bn`).
- **`A+` Accessibility Mode** — 115% text scaling with high-contrast text and borders for elderly and Divyangjan users.
- **Golden-Hour `02:00:00` countdown** with one-tap `1930` NCRP routing and `XXNCRP` 14-digit acknowledgement validation.
- **SHA-256 victim receipt** — evidence is hashed with Web Crypto before a byte leaves the device.

### Pillar 2 · Officer Workbench — police forensic co-pilot
- **Multi-bank CSV normaliser** — SBI/HDFC/ICICI exports mapped to UTR, amount, IST timestamp and bank, whatever the column names.
- **Cytoscape fund-flow graph** driven by the active route `caseId` or the selected node (never a hardcoded wallet).
- **Section 94 BNSS 2023** production notice with **Section 107 BNSS 2023** attachment / restoration application and proportional dilution safeguard.
- **Section 63(4) BSA 2023 dossier** — Part A (IO) and Part B (forensic examiner) certificate, SHA-256 table and dilution annexure. The server re-hashes stored evidence at export and refuses on mismatch; when export fails the screen shows that error and issues no stand-in document.

---

## What the first hour does — and why it is different from 1930/CFCFRMS

- **First hour:** Q-Netra locks the evidence (SHA-256 hashes, hash-chained custody), routes the victim to 1930/NCRP and drafts the bank notice. Fund-flow beyond the first hop, mule risk scoring and dilution depend on the bank's Section 94 reply and its timeline. The Golden-Hour timer is a reminder to call; it is not a new freeze mechanism.
- **What 1930 already does:** a 1930 complaint already routes a first-hop hold through CFCFRMS to bank nodal officers. Do not present that routing as new.
- **Lead value — the court-stage evidence pack:** Section 63(4) BSA 2023 dossier (Part A and Part B), chain of custody, and a defensible taint calculation with the method named. Speed is secondary.
- **Evidence authenticity:** a digest proves a file did not change after upload, not that the source statement was genuine. Uploaded victim statements and claimed amounts are marked **claimed by victim** until verified against a bank-signed document or the bank's Section 94 reply.
- **Dilution method:** proportional dilution (`proportional_dilution_v1`). Reason: the pre-balance is treated as clean, so each receipt splits the tainted amount by the balance it joins. FIFO or LIFO would give a different ratio; the method is printed on every output and the dossier.
- **Crypto tracing:** crypto tracing is live, not yet proven on a real case.

---

## What is real vs. synthetic pilot data

The pilot runs on a seeded 2026 dataset because real FIRs are not ours to publish. The distinction below is the one we would want a judge to hold us to: anything marked **real** is computed at runtime, in the browser or in the FastAPI service, and you can re-run it yourself in under a minute.

| | Capability | Where the proof is |
|---|---|---|
| **Real & live** | SHA-256 hashing of an evidence file before parsing | `frontend/hooks/useFileIngest.js` (`computeSha256Hex`), visible as the hash line under any loaded statement |
| **Real & live** | Hash-chained custody ledger verified on the server (HMAC chain + anchors) and shown by the badge | `backend/app/audit.py`, `GET /api/v1/cases/{id}/audit-trail`, `frontend/components/organs/AuditTrailTable.jsx` |
| **Real & live** | `0.03 ms` per on-device Q-Sahayak extract + reply with `0` network egress (Node, 200 runs, 2026-12-24) | `frontend/lib/qsahayakEngine.js` (`extractFields`, `buildLocalReply`); DevTools Network shows no `q-sahayak` request |
| **Real & live** | SBI / HDFC / ICICI / Axis / PNB CSV parser with header auto-map, preamble skip, per-row validation | `frontend/app/officer/tools/page.jsx` and `backend/app/routers/ingest.py` (`_detect_bank`); feed it a bad UTR, amount or timestamp and read the rejection table |
| **Real & live** | Proportional dilution math engine (`proportional_dilution_v1`, method and reason printed on every output and the dossier) | `backend/app/routers/forensics.py` (`/api/dilution/calculate`), `frontend/components/organs/DilutionCalculator.jsx` |
| **Real & live** | Admissibility / provenance label: uploaded victim statements and claimed amounts show `claimed by victim` until a bank-signed document or bank reply confirms them | victim receipt, money trail, Section 63(4) dossier Annexure I and V |
| **Real & live** | Section 168 / 94 / 106 BNSS notice generator | `frontend/components/organs/AssistiveCoPilot.jsx`, `backend/app/routers/reporting.py` |
| **Real & live** | Section 63(4) BSA Part A / Part B dossier renderer | `exportBsaPdf` in `frontend/lib/api.js` (authenticated server call; errors shown, no stand-in) and `backend/app/routers/reporting.py` (server PDF, measured 371 ms) |
| **Real & live** | Per-tab RBAC (`sessionStorage`, auditor read-only) | `frontend/lib/session.js` — sign in as two roles in two tabs and watch them stay separate |
| **Synthetic pilot dataset** | Seeded 2026 cases `CYB-2026-089`, `CYB-2026-094`, `CYB-2026-101`, `CP-CYBER-2026-001` and the sample SBI statement rows | `backend/app/store.py`, `docs/Demo_SBI_CyberFraud_Statement.csv` |
| **Real & live** | Deterministic wallet risk score (0–100) with one reason per rule, computed from the stored case graph | `backend/app/case_intel.py` (`case_graph_rules`), `GET /api/risk/{wallet}` |
| **Synthetic pilot dataset** | VASP nodal-desk details and the freeze SLA figures shown against seeded wallets | `backend/app/vasp_intel.py` |

Swap the synthetic half for a live deployment with `docker compose up`: the same screens then read PostgreSQL through the FastAPI routes, with no UI change. Neo4j stays optional and serves graph hops only when `QNETRA_USE_NEO4J=1`.

## System architecture

```
┌────────────────────────────────────────────── Browser (officer / citizen) ──┐
│  On-Device Engine                                                            │
│    Web Crypto SHA-256  ·  Q-Sahayak triage (0.03 ms, 0 egress)  ·  PapaParse  │
│    server-verified custody chain  ·  per-tab RBAC in sessionStorage           │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │  CSV / webhook / case intake (no citizen text)
                                ▼
┌──────────────────── FastAPI · live on Render, DB on Neon (Singapore) ────────┐
│  auth (JWT RBAC)  ·  ingestion  ·  reporting  ·  vasp_intel                   │
│  PostgreSQL (cases, audit_logs)          Neo4j (wallet graph, Cypher rules)   │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │  every action appended, never edited
                                ▼
┌────────────────── Immutable hash-chained ledger ─────────────────────────────┐
│  prev_hash | action | actor | timestamp | payload  →  SHA-256                 │
│  verified on the server on every load and on “Verify Chain”                   │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                ▼
┌────────────── Bank / FIU-IND VASP Sec 94 notice  ·  BSA Sec 63(4) dossier ───┐
│  Part A (IO) + Part B (examiner)  ·  dilution annexure  ·  print / save PDF   │
└──────────────────────────────────────────────────────────────────────────────┘
```

Measured on 2026-12-24 on a fresh local audit database (warm server, Windows laptop); hosted numbers are not claimed:

| Benchmark | Measured |
|---|---|
| Complaint submit → citizen sees case details | **88.1 ms** median of 5 (POST 50.4 ms + GET 37.0 ms) |
| Case load → first intelligence result (graph + analytics, parallel fetch) | **47.3 ms** median of 5 (90.8 ms sequential) |
| Wallet risk rule score | **70–150 ms** (CP-CYBER-2026-001 mule 0xA7F367e92d11b890 = 70/100 CRITICAL) |
| AI agent pre-analysis (deterministic engine) | **38–64 ms** |
| Section 63(4) server PDF dossier | **371 ms** (55,933 bytes) |
| Audit chain verify (260 rows) | **62 ms** |
| Q-Sahayak on-device triage (extract + reply) | **0.03 ms** per call, **0** requests to any model endpoint |
| Keyless on-chain lookup (ETH / TRON) — crypto tracing is live, not yet proven on a real case | **1818 ms / 983 ms** (public internet providers) |
| Citizen message egress | **0** — the engine runs in the tab |

## Statutory & regulatory compliance

| Provision | Where it is implemented |
|---|---|
| **Section 63(4) BSA 2023** — Part A / Part B electronic evidence certificates | `backend/app/routers/reporting.py`, `frontend/lib/api.js` (server PDF only; a failed export shows an error) |
| **Section 94 BNSS 2023** — production of records and request for immediate lien through CFCFRMS | `frontend/components/organs/AssistiveCoPilot.jsx` |
| **Section 107 BNSS 2023** — application to the Magistrate for attachment, forfeiture or restoration, proportional freeze only | Freeze notice and dossier annexure |
| **I4C CFCFRMS / 1930** — golden-hour reporting and NCRP acknowledgement | `frontend/components/GoldenHourBanner.jsx`, `frontend/app/citizen/helpdesk/page.jsx` |
| **Data location** — not India-localised today: the live database is Neon Postgres (AWS Singapore), API on Render, frontend on Vercel | `docs/DEPLOY_READINESS.md`; the Section 63(4) certificate prints only the operator-set `HOSTING_LOCATION` and makes no region claim when it is unset (`backend/app/config.py`, `backend/app/routers/reporting.py`) |
| **FIU-IND PMLA** — VASP reporting status and nodal desks | `backend/app/vasp_intel.py`, `frontend/app/officer/vasp-directory/page.jsx` |

---

## Proportional dilution & deterministic risk

```
New taint ratio = Dirty received  /  Total balance post-receipt
                = (received x prior ratio) / (pre-balance + received)
```

Method: **proportional dilution (`proportional_dilution_v1`)**. Reason: the pre-balance is treated as clean, so each receipt splits the tainted amount by the balance it joins. FIFO or LIFO would give a different ratio; the method name and reason are printed on every dilution output and in the dossier Annexure IV. Each hop decays the tainted share; the final figure bounds how much of a balance may lawfully be frozen, so innocent customer funds and commingled exchange liquidity pools are never swept up.

Deterministic rule-based risk (0-100) from the stored case graph: **+20** mixer exposure, **+20** scam-cluster proximity (reachable CRITICAL tier or sanctioned cluster), **+15** cross-chain bridge traversal, **+15** rapid fan-out (two or more same-asset outgoing transfers inside 120 seconds). Every point names the node or edge that produced it. A wallet that fires no rule scores 0 LOW; a court PDF prints UNSCORED when nothing fired (see [`docs/CLAIM_AUDIT.md`](docs/CLAIM_AUDIT.md)).

---

## Presentation script — 4 minutes

Every officer and citizen screen has a **Voice guide → Explain this screen** button that reads the screen aloud with live captions (Hindi included). The captions are exactly the words below, so the product and the pitch never drift apart.

| Time | Screen | Click | Say |
|---|---|---|---|
| 0:00 | `/login` | — | "A cyber fraud victim in India calls 1930 in the first hour; 1930 already routes a first-hop hold. What that first hour does not produce is a court-ready evidence pack. I'm Pranshu, this is Q-Netra." |
| 0:20 | `/login` | **Demo: Citizen (Victim)** → **Sign In** | "Three roles in one product: victim, investigating officer, compliance auditor. Start where the clock starts." |
| 0:35 | `/citizen/helpdesk` | Point at the countdown; **Voice guide → Explain this screen** | "The golden hour, running live. No lawyer, no hash, no statute — three steps." |
| 1:00 | Q-Sahayak | *"I transferred ₹2,85,000 from HDFC to wallet TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE 25 minutes ago"* | "She describes it in her own words. Q-Sahayak extracts the amount, the bank and the wallet, and answers in her language — six languages, no API key required." |
| 1:25 | Q-Sahayak | Switch language to **हिन्दी** | "Same product, same case, her language." |
| 1:35 | `/officer/dashboard` | Scroll to the ledger | "On the officer's side it is already triaged — the cards are sums over the case queue the server returned, and a new citizen submission is flagged before anyone opened a file." |
| 1:55 | Ledger | Point at **[✓] SERVER CHAIN VERIFIED** | "Each entry hashes the one before it. The server already verified every keyed digest and its anchors. Section 63 BSA, not a slide." |
| 2:10 | `CP-CYBER-2026-001` | **Launch Investigation** — let the graph draw, stay quiet 2 s | "This is the money moving: ₹4.70 lakh out of SBI by UPI, 5,200 USDT at WazirX, then split across a bridge and a mixer, in six minutes of stored timestamps." |
| 2:35 | Workspace | Point at **70/100 CRITICAL**, then the four rules | "Seventy, and every point has a reason: mixer exposure, scam-cluster proximity, bridge traversal, fan-out. Ask me why any number is what it is." |
| 2:55 | Dilution panel | Then **Sec 63(4) BSA Dossier — Open / Print** | "Courts don't ask whether the money is dirty, they ask how much of the account is. The tainted share falls on each hop, so we freeze only that share, not the account. One click, and the dossier is out in under half a second." |
| 3:20 | Dossier modal | Stop on the Section 94 line | "And it says what it is: an analytical lead, not a finding of guilt, requiring independent verification under Section 94 BNSS. We don't accuse anyone; we make the first hour defensible." |
| 3:40 | Dispatch (Auditor) | On `/officer/dashboard`, sign in as **Demo: Compliance Auditor**, then press **Dispatch** on case `CYB-2026-089` and show the read-only banner | "The auditor verifies everything and dispatches nothing. Separation of duty is in the product." |
| 3:55 | — | Hands off the laptop | "In the first hour Q-Netra locks the evidence, routes to 1930 and drafts the bank notice. The full trail and the taint figure wait for the bank's Section 94 reply." |

**If it breaks:** pre-signed-in tab for a slow login · refresh once for a blank graph · captions carry the voice if audio is blocked · the amber chip is deliberate — "every screen runs the same contracts the FastAPI service exposes; `docker compose up` swaps seeded data for live ingestion with no UI change."

**Answers ready:** risk score = four fixed-weight rules with a reason string each · AI extracts deterministically so a hallucinated UTR never reaches the form · offline is a procurement requirement, not a fallback · who pays = cyber cells and bank AML desks, dossier generator as the wedge.

---

## Demo credentials

| Role | Email | Password |
|---|---|---|
| Lead Investigator | `admin@cybernautics.in` | `Admin@123` |
| Compliance Auditor | `auditor@cybernautics.in` | `Auditor@123` |
| Demo Citizen | `victim.demo@citizen.in` | `Citizen@123` |

On the hosted prototype the LIVE/DEMO switch shows the demo buttons when the server allows demo sign-in. A demo sign-in is a real server session from the API demo route with the three mock accounts; every screen then reads the same API, but the demo session sees only demo-marked rows and is refused (403) on every write, including filing a complaint. Production keeps demo sign-in off unless an operator switches it on. If the API is unreachable, sign-in shows an error and no session is created.

**1-click demo:** open `/officer/investigate/CP-CYBER-2026-001` and press **"Load Sample SBI Fraud CSV (Demo)"** — the sample runs through the real ingest path (Web Crypto SHA-256 → header detection → IST normalisation → graph).

**Judge run-sheet (10 minutes):** 5 minutes on [`docs/pitch-deck.html`](docs/pitch-deck.html) (problem → pillars → workflow → why it wins → impact), then 5 minutes live: citizen helpdesk (Golden Hour, A+, NCRP) → officer dashboard → sample CSV load (hash) → Verify Chain → node risk 70/100 → Sec 63(4) BSA dossier → VASP directory.

---

## Quickstart

```bash
# Full stack (PostgreSQL + Neo4j + FastAPI + Next.js)
cp .env.example .env
docker-compose up --build          # frontend :3000 · backend :8000

# Backend only
cd backend
python -m venv .venv && .venv/Scripts/Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# Frontend only
cd frontend
npm install
npm run dev                        # http://127.0.0.1:3000
```

Verification: `python -c "from app.main import app; print('BACKEND_OK')"` in `backend/`, and `npm run build` in `frontend/`.

---

## Repository map

```
qnetra-enterprise/
├── backend/app/
│   ├── routers/        auth · cases · citizen · officer · reporting · vasp · forensics
│   ├── security.py     PBKDF2-SHA256 hashing (hmac.compare_digest)
│   ├── vasp_intel.py   FIU-IND directory and node enrichment
│   └── store.py        seeded cases, audit chain
├── frontend/
│   ├── app/citizen/    Q-Sahayak helpdesk, my cases
│   ├── app/officer/    dashboard, investigate/[caseId], vasp-directory
│   ├── components/     GoldenHourBanner, QSahayakBot, organs/*
│   ├── hooks/          useFileIngest (SHA-256 + CSV normaliser)
│   └── lib/            api.js (API client), translations, a11y
├── docs/               pitch deck, sample statement, spec
├── docker-compose.yml  ap-south-1 Mumbai pinning
└── vercel.json         bom1 region
```

---

## Mandatory statutory disclaimer

> **This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.**
>
> Every freeze notice and dossier is a draft for the Investigating Officer's review and signature (DSC). All figures are demonstration data.

Proprietary — Cybernautics. All rights reserved.
