# Q-Netra — Architecture

How a request moves through the system, as the code at `main` `25a1b4c` shows it. Read
`docs/SPEC.md` for the screens and routes. Anything not confirmed in the code is marked
"(unconfirmed)".

## 1. Deployment shape

```
Browser (Next.js 15 on Vercel, region bom1)
  │  fetch, JSON or multipart, Bearer JWT
  ▼
FastAPI (one machine, Fly.io region bom)  ──►  Postgres 16 (cases, users, audit, evidence rows)
  │                                        └─►  disk volume: evidence blobs
  └──►  Neo4j 5.15 (optional, off in the pilot)
```

Local dev: `docker compose up -d postgres neo4j`, then uvicorn on `127.0.0.1:8000` and
`next dev` on `127.0.0.1:3000`. Compose binds data ports to loopback only.

`vercel.json` pins `regions: ["bom1"]` for RBI localisation. The API runs in `bom` because a
case write holds a process lock and audit state is mirrored in memory; two API machines
would fork the chain. `backend/fly.toml` therefore keeps one always-on machine.

## 2. Request flow

1. A page in `frontend/app/` calls a function in `frontend/lib/api.js`. That file is the one
   API client: it adds the base URL (`NEXT_PUBLIC_API_URL`), the token from `lib/session.js`,
   the timeout (10 s, or 30 s for report and upload) and the 401 handling.
2. `api()` sends `fetch` to FastAPI. A 401 clears the session and redirects to `/login`.
3. FastAPI matches the route in `backend/app/routers/`. `backend/app/main.py` registers every
   router and one legacy `/api/auth/*` alias.
4. The route resolves the caller. `get_current_user` decodes the JWT and then reads the
   `users` row from Postgres on every request, so a role change or a deletion applies at once.
   Guards: `require_staff` (no citizen), `require_writer` (no auditor or citizen),
   `require_admin` (admin roles only), `machine_or_staff` (Bearer token or `X-API-Key`).
5. The route reads or writes the case through `backend/app/store.py`. A write takes
   `locked_case(case_id)`, changes the dict, then `save_case` writes the whole JSON to
   `cases` in one transaction and updates the in-memory index.
6. Every action appends one row to `audit_logs` through `add_audit`, under one lock. The
   digest covers every stored field and links to the previous row.
7. The route returns Pydantic models from `backend/app/models.py`. The page shows loading,
   error and empty states; the backend wins on any disagreement.

Graph reads (`GET /api/hops/{wallet}`) go to Neo4j only if `QNETRA_USE_NEO4J` is on and the
driver answers within 3 s. Otherwise `forensics.py` falls back to the case document (and to
`graph_store.FALLBACK` when the case has no such wallet). Neo4j is a convenience path, not the
source of truth.

Graph intelligence lives in `backend/app/case_intel.py` and runs on the stored case document
with no external service: `detect_patterns` (mixer, bridge, sanctioned cluster, fan-out burst,
split-and-merge layering, pass-through chain, structuring, MAD amount outlier, round-trip
flow), `graph_metrics` (connected components, Brandes betweenness, choke point, shortest
cash-out path), `score_wallet` (explainable role and ratio-based flow rules, documented in
`docs/RISK_SCORING.md`) and `analyze_case` (the officer co-pilot / agent pre-analysis).
Known scam patterns are a data file (`backend/app/data/scam_patterns.json`) matched by
`backend/app/scam_patterns.py` against the graph, person records and cash-out hops; they
add a capped supportive rule only (10 points, below the ELEVATED band), with the exact
evidence listed. Detail: `docs/SCAM_PATTERNS.md`.

A hop means an address in the chain; an edge means one transfer between two addresses.
`GET /api/v1/cases/{id}/graph/analytics` exposes the metrics; `/api/risk/{wallet}`,
`/api/v1/analyze/{id}`, `/api/v1/officer/ai-agent/{id}`, citizen triage text and the
Section 63 PDF risk annexure all use this one engine, so they cannot disagree.

The fiat money trail lives in two Postgres tables, `case_persons` and
`cashout_hops`, with routes in `backend/app/routers/cashout.py`. A person
record holds the FIR fields (name, aliases, phone, UPI IDs, bank account, IFSC,
PAN, role, FIR reference) and links to graph wallets, accounts and transactions
by node id and edge id. A cash-out hop records one fiat-side transfer (amount
with one currency, date, source reference, exhibit and party links) and follows
the previous hop through `previous_hop_id`; `GET /api/v1/cases/{id}/cashout-hops`
returns the ordered victim-to-cash-out trail with any chain breaks. Person
records add only the supportive `person_link` +5 rule to `score_wallet`; they
never decide a tier. End-to-end flow and fields: `docs/MONEY_TRAIL.md`.

Every stored amount carries one unit: graph nodes hold `amount`, `asset` and
`decimals` (`INR` 2, `USDT` 6; unknown asset `null`), edges add `decimals` and
the transfer `status`, and case totals are kept per asset in `totals`. CSV
intake reads the `status` column, and the `failed_attempts_then_success`
pattern reads only that stored edge `status` field. Migration
`0020_amount_units_status` rewrites existing case documents in the `cases`
table; there are no separate amount columns to alter.

JWT signing uses PyJWT (`backend/app/auth.py`); `python-jose` was removed on 2026-12-24.

## 3. Auth

- Login (`POST /api/v1/auth/login`) checks the PBKDF2 hash with `hmac.compare_digest` and
  returns an HS256 JWT: `sub` = email, `role`, `exp` = 24 h. The secret is `JWT_SECRET_KEY`;
  production refuses to boot with the demo secret.
- Passwords live only in `users.password` as a PBKDF2-SHA256 hash (`app/security.py`).
- Self-registration always creates a Citizen. Staff accounts are created by an administrator.
- Roles are strings compared case-insensitively. Read-only: auditor, compliance auditor,
  citizen. Admin: lead investigator, admin, administrator, agency admin, super admin.
- Machine clients use `X-API-Key`. Only `sha256(key)` is stored; the raw key is shown once at
  creation. Ingest accepts a key or a writer token.
- Demo sign-in (`POST /api/v1/auth/demo-login`) signs in the three mock accounts only,
  while demo mode is on. Demo mode is on when `DEMO_LOGIN_ENABLED=1`, in non-production,
  or when the `runtime_settings` row `demo_login_enabled` says so; with no row it defaults
  to on in non-production and off in production. `GET /api/v1/auth/demo-mode` is public;
  `PUT` needs an admin and writes an audit row. Real staff/admin accounts use the real
  login path. A demo session is refused on every write route (`refuse_demo` /
  `require_writer`) and reads `is_demo` case rows only (`assert_case_access`,
  `page_cases`), so the showcase queue and the live queue never mix.
- The login throttle and the intake limits (`app/ratelimit.py`) are in-process. They are
  correct only while one API process runs.
- CORS is an allow-list (`CORS_ORIGINS`), credentials off, because the token travels in the
  `Authorization` header.
- The client IP comes from `app/net.py`, which trusts only the proxy CIDRs in
  `TRUSTED_PROXY_CIDRS`. The raw `X-Forwarded-For` is never trusted.

## 4. Evidence handling

1. A citizen files a complaint. `POST /api/v1/citizen/cases` mints the case id from the
   Postgres sequence, stores the case, and returns a random `upload_token`. Only its SHA-256
   and a 24 h expiry are stored on the case.
2. The browser hashes the file with Web Crypto before upload (`hooks/useFileIngest.js`).
3. `POST /api/v1/citizen/cases/{id}/evidence` accepts a multipart file plus `client_sha256`
   and the token. The route:
   - checks the token (hash match, not expired) before the blob is written; a refused token
     leaves no orphan blob;
   - caps the size at `MAX_UPLOAD_MB` and returns 413 over the cap;
   - hashes the bytes on the server and returns 400 `TAMPER_DETECTED` on a mismatch, with an
     `EVIDENCE_REJECTED` audit row;
   - writes the blob once at `EVIDENCE_DIR/<sha256>` and inserts an `evidence_files` row
     with `uploaded_at_utc` (and the legacy `uploaded_at_ist` name);
   - burns the upload token and appends `EVIDENCE_UPLOAD` with the real client IP in one
     transaction with the evidence row.
4. Evidence is write-once. No route edits a blob or its hash. Each stored blob is
   marked read-only after its first write as a local WORM guard; a production
   deployment puts `EVIDENCE_DIR` on separate storage with object lock (see
   `docs/DEPLOY.md` section 7).
5. `POST /api/report/sec63-pdf` (writer only) checks case scope (404/403), verifies the keyed
   audit chain and anchors (409), loads the rows, re-hashes each blob (409 on a missing or
   altered file), builds the PDF from stored rows only (no caller-supplied image), embeds the
   bundled Noto fonts, inserts one immutable `generated_reports` row, and only then appends
   `EXPORT_PDF` with the PDF digest and resolved client IP.
6. The browser never builds a court document. On a failed export it shows the server message
   and downloads nothing.

The audit chain format, the digest and the ordering rule are in `docs/PROJECT_STATE.md`
section 3 and in `backend/app/audit.py`. `frontend/lib/chain.js` rebuilds the string only to
check the server chain; it never writes one.

## 5. Frontend and backend boundary

- The frontend owns presentation and the on-device helper: speech, the golden-hour timer,
  CSV parsing, Web Crypto hashing, per-tab session. It does not own a case id, a risk score,
  an audit digest or a PDF.
- The backend owns identity, roles, case state, numbering, evidence bytes, hashes, the audit
  chain and every document.
- There is no offline demo path. The browser calls the API for demo sign-in and shows
  the server error when the call fails.
- `app/api/q-sahayak/route.js` is a Next route handler kept for the on-device helper. It does
  not proxy to FastAPI (unconfirmed whether any page still calls it).

## 6. Runtime start

`backend/app/main.py` uses a lifespan handler: `bootstrap()` runs Alembic migrations under
`pg_advisory_lock(732405112)`, sweeps stale `.part` upload files, seeds the three accounts
when their passwords are set in the environment, seeds the demo cases when the table is
empty, and loads the cases and the audit chain into memory. Neo4j seeding happens only with
`QNETRA_SEED_NEO4J=1` and never blocks boot. Neo4j also requires `NEO4J_PASSWORD` when
`QNETRA_USE_NEO4J=1`.

Non-case reads: `/health` is a short public probe and `/health/details` (staff) carries
diagnostics; `/api/v1/vasp/directory` and `/api/v1/dashboard/summary` are static/aggregate
non-case reads and write no audit row.

BYOK provider keys are per owner: the provider list, enable switch and active key are
filtered by owner. The anonymous citizen helper uses the key owned by `LLM_KEY_OWNER`
(defaults to the seeded admin account).

Production config checks in `backend/app/config.py` fail the boot when the database points at
localhost, when the JWT secret is the demo value, or when no database password is set.

## 7. Where to change what

| change | file |
|---|---|
| a new API route | `backend/app/routers/`, then register it in `main.py` |
| a new table or column | a new Alembic revision; never edit a migration that ran |
| a new screen | `frontend/app/.../page.jsx`; call `lib/api.js`, not `fetch` |
| a new API call | add one function to `lib/api.js` |
| a role rule | `backend/app/auth.py` only |
| the audit digest or chain | `backend/app/audit.py`; add a test in `backend/tests/` |
| a deployment value | `docs/DEPLOY.md` and the platform settings, never the repo |
