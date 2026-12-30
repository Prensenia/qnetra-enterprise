# Q-Netra — Project State

Date: 2026-12-24. This file describes what the system does **now**, at `main`
`25a1b4c` plus the clean-up commit. Read it before you change the
audit chain, the evidence store or the Section 63 export: those three are the
parts a court case depends on.

---

## 0. Pushed

On 2026-12-24 `main` is at `25a1b4c`, which carries the LIVE/DEMO toggle
(`1d69153`, `25a1b4c`); this clean-up adds the demo/test row marking and the
docs. Earlier pushes carried the demo fixes and the audit fixes (`55b794f`,
`df3d086`). The Render and Vercel deploys are run by Pranshu.

## 1. What runs where

| part | stack | entry point |
|---|---|---|
| backend | FastAPI + SQLAlchemy + Alembic, Python 3.12 | `backend/app/main.py` |
| database | Postgres 16 (Docker compose, service `postgres`) | `docker compose up -d postgres` |
| graph | Neo4j — **optional** | `backend/app/graph_store.py`, seeded by `backend/seed_neo4j.py` |
| frontend | Next.js 15 app router, JavaScript + JSDoc types (`checkJs`, `strict`) | `frontend/app` |

The backend boots without Neo4j. `/health` reports `graph.enabled=false` and the
graph features return an empty result, not an error. Postgres is required: the
app runs migrations on boot and refuses to start if it cannot reach the DB.

Local run:

```bash
docker compose up -d postgres
cd backend && ../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

`frontend/.env.local` needs `NEXT_PUBLIC_API_URL`. Demo mode follows the runtime
server switch (section 14); `NEXT_PUBLIC_DEMO_MODE` is not read by the
frontend.

---

## 2. What the server owns

After this pass the browser is a renderer. It no longer decides truth.

| fact | owner | where |
|---|---|---|
| case id | Postgres sequence `qnetra_case_seq` | `app/db.py: next_case_sequence` |
| case writes | one lock per case + one transaction | `app/store.py: locked_case` |
| audit digest | server only | `app/audit.py: digest` |
| evidence bytes | content-addressed blob on disk, plus an optional Postgres copy in `evidence_blobs` when `EVIDENCE_STORAGE=db` | `app/db.py: EVIDENCE_DIR`, `app/models.py: EvidenceBlob` |
| evidence hash | re-computed from the blob at export (disk first, then Postgres) | `app/routers/reporting.py: verified_evidence` |
| API keys | `sha256(key)` only | `app/store.py: add_api_key` |
| user identity and role | Postgres row, read per request | `app/auth.py: get_current_user` |
| client IP | the trusted proxy chain, not the raw header | `app/net.py: client_ip` |
| intake rate | 5 complaints per IP per hour, 10 uploads per case per hour, ai-helper 20/IP/hour + 500/day | `app/ratelimit.py` |

If the frontend and the backend disagree, the backend wins and the frontend
shows the error.

---

## 3. The audit chain

Format of the signed line, one line per row, exactly:

```
prev_hash|id|case_id|user_email|role|client_ip|timestamp_utc|action|details
```

* `prev_hash` is the previous row's `payload_sha256`, or 64 zeros for the first row.
* `payload_sha256` is `HMAC-SHA256(AUDIT_HMAC_KEY, prev_hash + canonical_json(fields))`
  (`backend/app/audit.py`). Rows written before the key existed have
  `digest_scheme = 'sha256'` and are verified by their old link and SHA-256 digest;
  they are counted and named as legacy, never presented as key-verified.
* `digest_scheme` is pinned in Postgres: a CHECK allows only `hmac` and `sha256`,
  and trigger `trg_audit_logs_digest_scheme_guard` refuses any demotion of an
  `hmac` row (migration `0013_audit_digest_scheme_guard`).
* Every new row also lands in `chain_anchors` with its sequence, HMAC and the HMAC
  before it, in the same transaction.

`GET /api/v1/cases/{id}/audit-trail` sends `chain_verified`, which is true only
when both the keyed chain links and the independent anchor table verify. A
missing anchor makes `chain_verified` false; the response also states
`chain_links_verified`, `anchors_verified`, `anchors_checked`, `unanchored_rows`
and the first bad index/anchor sequence. The browser badge
(`frontend/components/organs/AuditTrailTable.jsx`) shows that server verdict; it
does not replace it with a browser-side link comparison.

The chain is rebuilt in a defined order from the row links (`chain_order`), and
`/api/v1/audit/verify` reports the same flags for staff.

---

## 4. Evidence and the Section 63(4) certificate

1. `POST /api/v1/citizen/cases/{case_id}/evidence` checks the upload token
   **before** storing the blob, then writes the content-addressed bytes at
   `EVIDENCE_DIR/<sha256>`, writes an `evidence_files` row with `client_sha256`,
   `server_sha256`, `storage_path`, `uploaded_at_ist` (legacy name) and
   `uploaded_at_utc` (the truthful field; migration `0015_evidence_uploaded_at_utc`
   backfilled it from the stored UTC value), and audits `EVIDENCE_UPLOAD` with
   the real client IP. A failed commit removes a blob this request created.
   When `EVIDENCE_STORAGE=db`, the same transaction also writes one `evidence_blobs`
   row (migration `0016_evidence_blobs`) with the evidence id, sha256, size and
   bytes, so the exhibit survives a redeploy on a host with no persistent disk.
   The default stays disk-only for local dev and tests. The Neon free plan holds
   0.5 GB in total, so this table must stay small.
2. The upload token is stored as a hash with a 24 h expiry and is burned on the
   first successful upload. Startup sweeps `.part` temp files older than an hour.
3. `POST /api/report/sec63-pdf` (`require_writer`) then:
   * checks the case and its scope — unknown is 404, out-of-scope is 403;
   * verifies the keyed audit chain and the anchors — a failure is 409;
   * loads the `evidence_files` rows — none means 409;
   * re-hashes each blob from disk, or from `evidence_blobs` when the disk file is
     gone, and compares it with `server_sha256` — a mismatch means 409 and no
     document. A disk-only row with no DB copy keeps the same clear 409 message;
   * builds the PDF from rows this server holds; no caller-supplied image, hash,
     score or name is trusted. P17-F01 removed the caller PNG / Annexure II
     entirely: the certificate has only server-generated content;
   * renders with bundled Noto Sans and Noto Sans Devanagari fonts
     (`backend/app/fonts/`), so Devanagari and the rupee sign are not tofu;
   * inserts one immutable `reports` row with a unique `RPT-<case>-<uuid12>`;
   * audits `EXPORT_PDF` **after** the PDF exists, with `sha256=<pdf bytes>` and
     the IP from `resolve_client_ip`.

The PDF streams are uncompressed, so an examiner can `grep` a digest out of the
exhibit. The frontend has no fallback: a failed export shows the server message.

Status convention (P17-F02): 404 = case or record does not exist; 403 = caller
may not see it (citizen owner mismatch, unverified email, other unit); 409 =
visible case but export precondition failed (missing evidence, hash mismatch,
unverified chain). `backend/app/access.py` and `reporting.py` share this rule.

---

## 5. Data model changes

Migration `0002_audit_and_evidence` adds:

* `audit_logs.client_ip`
* `evidence_files.storage_path`, `evidence_files.size_bytes`
* `api_keys.key_sha256` (unique index)
* sequence `qnetra_case_seq` (starts at 102)
* drops the duplicate `audit_log` table; `audit_logs` is the only chain

Rules:

* Never rewrite a case document in place to fix an audit row. Append.
* Never delete evidence or audit rows. If something is wrong, append a
  correction row that names the earlier row.
* Never commit `backend/evidence_store/`. It holds victim data.

Migration `0016_evidence_blobs` adds `evidence_blobs` (`evidence_id` primary key
and foreign key to `evidence_files.id`, `sha256`, `size_bytes`, `content`). It is
write-once beside its evidence row and read on download and Section 63 export.
With `EVIDENCE_STORAGE=db`, upload writes the row; without it, nothing changes.

Migration `0017_runtime_settings` adds `runtime_settings` (`key` primary key,
`value`, `updated_by`, `updated_at`). It holds the demo-mode switch so an
operator can turn demo sign-in on or off without a Render env change. No env
var is required; the switch defaults to on when no row exists.

Migration `0018_demo_test_rows` adds `is_demo` (boolean, default false) to
`users` and `cases` and backfills only demo/test rows: `mock.*` users, the three
demo sign-in accounts, cases `CYB-2026-102` to `CYB-2026-116`, and any case
filed by a `mock.*` address. Seeded cases (`089`, `094`, `101`,
`CP-CYBER-2026-001`), real rows and the audit chain are not changed. No row is
deleted.

---

## 6. Frontend states that must stay

| screen | required states |
|---|---|
| dashboard | loading, live, 401 → login, 5xx → error panel with Retry; no demo queue |
| investigate | loading, ready, notFound, error |
| case submitted / my cases | live read via `GET /api/v1/citizen/cases/{id}`, empty state |
| helpdesk | name, mobile and city are required and stored on the case |
| dispatch | addressees and evidence come from the case graph and the API |

Sandbox chip: it starts off. It turns on when the login page LIVE/DEMO switch is
set to DEMO or a real API call fires `qnetra:backend-unreachable`, and turns off on
the first successful API response (`qnetra:backend-live`).

The graph is keyboard reachable: a `<select>` of nodes drives the same selection
as a click.

---

## 7. Checks

Every command below was run for this state. Run them from the repo root unless the
path says otherwise; the venv is at `.venv`.

Backend:

```bash
./.venv/Scripts/python.exe -m ruff check backend
./.venv/Scripts/python.exe -m ruff format --check backend/app backend/tests
cd backend
../.venv/Scripts/python.exe -m pyright                    # basic, whole backend
../.venv/Scripts/python.exe -m pyright -p pyright-strict.json   # strict: audit, net, ratelimit
../.venv/Scripts/python.exe -m vulture app tests --min-confidence 80
POSTGRES_HOST=localhost ../.venv/Scripts/python.exe -m pytest tests -q
```

Frontend (from `frontend/`):

```bash
npx tsc --noEmit
npx knip
npx next build
```

Security:

```bash
gitleaks dir . --config .gitleaks.toml --redact
semgrep scan --config p/python --config p/javascript --config p/ci --metrics off
```

`pytest` needs a live Postgres on `localhost`; the DB-bound tests skip when it is
absent, so a green run with skips does **not** prove the export path.

## 7a. Repo tooling

| file | what it does |
|---|---|
| `AGENTS.md` | the rules for a change here: scope, dead code, types, evidence, git |
| `CONTRIBUTING.md` | run, test, check and commit steps |
| `CODEOWNERS` | review owners, with the evidence and audit paths called out |
| `.pre-commit-config.yaml` | ruff, ruff-format, pyright strict, detect-secrets, gitleaks, codespell, trailing whitespace, end-of-file |
| `.codespellrc` + `.codespell-ignore` | spell check settings and the domain words it must not "fix" |
| `commitlint.config.mjs` + `.githooks/commit-msg` | Conventional Commits, enforced without Node |
| `.editorconfig` | LF, final newline, 4 spaces for Python, 2 for the rest |
| `backend/pyproject.toml` | ruff (line 140, `E4/E7/E9/F`) and pyright (basic) and pytest paths |
| `backend/pyright-strict.json` | pyright `strict` for `audit.py`, `net.py`, `ratelimit.py` |
| `frontend/.prettierrc` | the style the code already uses (no semis, single quotes, 140 cols) |
| `.gitleaks.toml` | secret scan; dependency trees, `.env` and evidence blobs excluded |
| `.github/workflows/ci.yml` | the same checks on push and pull request, with Postgres |
| `.github/dependabot.yml` | weekly grouped updates for pip, npm, actions and docker |

Turn the commit hook on once per clone:

```bash
git config core.hooksPath .githooks
```

The full-backend pyright check is **not** a pre-commit hook: the hook has its own
Python environment and cannot import FastAPI, SQLAlchemy or httpx. It runs from the
project venv and in CI. The strict check does run in the hook.

## 7b. Counts

| severity | rows | fixed | open | won't fix |
|---|---|---|---|---|
| critical | 7 | 7 | 0 | 0 |
| high | 22 | 22 | 0 | 0 |
| medium | 23 | 23 | 0 | 0 |
| low | 15 | 12 | 2 (F-32, F-36) | 1 (L5) |
| **total** | **67** | **64** | **2** | **1** |

`docs/FIX_PLAN.md` carries the status of every row, and the reason on each row that
is not fixed.

M9 (12 px minimum) is fixed for officer body copy. Labels, chips and small
buttons outside it are still 9–11 px; `docs/UI_CHECK.md` lists them.

---

## 8. Tests

* `backend/tests/test_audit_chain.py` — digest fields, order, tamper detection.
* `backend/tests/test_sec63_route.py` — export from real evidence, 404 for an
  unknown case, 409 for no evidence, 409 when the stored blob was altered.
* `backend/tests/test_evidence_db_storage.py` — upload with `EVIDENCE_STORAGE=db`
  writes an `evidence_blobs` row, then download and Section 63 export still pass
  after the disk blob is deleted.
* `backend/tests/test_client_ip.py` — trusted-proxy X-Forwarded-For handling.
* `backend/tests/test_round2.py` — VASP directory auth, read-only dilution refusal,
  upload quota before auth, proof risk from a wallet label, queue tier, register
  email check, negative citizen amount.
* `backend/tests/test_round3.py` — proof annexure prints a cleared (known-good)
  wallet as CLEARED, not a score.
* `backend/tests/test_round4.py` — ingest webhook refuses negative and non-finite
  amounts.
* `frontend/tests/csp.test.js` — CSP keeps `frame-src 'self' blob:` so the proof
  PDF preview works.
* `frontend/tests/` — vitest checks for session, API helpers, the trusted-proxy
  client IP (`tests/net.test.js`), and others (`npm test`).

The backend tests use the real app and the real database. Add a test here when
you touch the export path or the digest.

---

## 8a. UI check, 2026-12-11

`docs/UI_CHECK.md` records a Playwright pass over ten pages at 1366x768 and
1920x1080. All twenty screenshots render clean, with the deliberate 404 as the
only logged error. The pass found and fixed one real defect: the audit ledger
reported a broken chain on every row, because a case view is not a contiguous
slice of the ledger (see section 3). The same session fixed the helpdesk demo
preset (three uncontrolled inputs) and a false "100% client-side · no upload"
caption on the tools page.

## 9. Still open

Four items are not fixed. Each reason is in `docs/FIX_PLAN.md` or below.

* **F-32** correlations scan every case on each request. Fixing it needs a node
  index kept in step with the JSON store on every save, plus a benchmark.
* **F-36** the login throttle is per process. A shared window needs a table and a
  migration. `fly.toml` keeps one machine, so it is correct today.
* **L5 won't fix** no paging or saved filters in the case list. The audit
  endpoints now take a `limit`; the queue is a product decision.
* **M9 partly** small labels and buttons are still 9–11 px (Narrator, the
  citizen helper, the demo footer, the login hint, one Fit button). Body copy is
  12 px. Listing them in `docs/UI_CHECK.md` was judged better than a blind bump.

Free-tier hosting limit: the live demo API runs on Render's free plan, which has
no persistent disk. Evidence files uploaded to the disk are lost when the service
restarts or redeploys. Setting `EVIDENCE_STORAGE=db` on Render also stores each
uploaded blob in the Postgres `evidence_blobs` table, so download and the Section
63 export read the DB copy after the disk file is gone (still re-hashed against
`server_sha256`). Without that setting, or for older disk-only rows, a missing
blob returns 409 with the same plain message that says the stored file is missing
from the server disk, so the app never serves or certifies bytes it cannot verify.
The Neon free plan has 0.5 GB of total storage, so large blobs need a paid plan or
an object store (see `docs/DEPLOY.md` section 7).

Limits that are known and accepted:

* The rate limiter is per process (see F-36). The login and public throttle maps
  are bounded (`MAX_KEYS`/`MAX_THROTTLE_KEYS` = 10000) and evict the oldest keys;
  the anonymous citizen `ai-helper` is limited per IP per hour and by a daily
  process-wide cap (`AI_HELPER_PER_HOUR` / `AI_HELPER_PER_DAY`).
* `TRUSTED_PROXY_CIDRS` must name the platform proxy on a real deploy; the
  default trusts only loopback, so a misconfigured proxy records the proxy IP.
* `ruff` runs `E4/E7/E9/F` only. Widening to isort/bugbear/pyupgrade touches every
  backend file, so it is a separate change.
* The Section 63(4) PDF carries the fields listed in section 4 and the BSA
  wording; legal review of the wording is still required.
* P06-F01 (deployment concurrency on the real host) stays UNVERIFIED: no Fly
  command was run here. The code keeps `WEB_CONCURRENCY = 1` and one machine.

## 10. Fix wave, 2026-12-19

Changes from the VibeBreaker re-check were applied in `backend/` and `frontend/`:

* Login page holds no demo passwords. Demo buttons call the Next server route
  `app/api/demo-login/route.js`, which reads server-side `DEMO_*_PASSWORD` (or
  `SEED_*_PASSWORD`) and calls the backend login; no client session is minted.
* `NEO4J_PASSWORD` has no default and is required when `QNETRA_USE_NEO4J=1`.
  `/health` is short and public; `/health/details` (staff) carries env, migration
  revisions and the provider name.
* A missing `SEED_*_PASSWORD` stops the seed; no generated password is printed.
* Wallet routes (`/api/hops`, `/api/risk`) resolve the stored case and call
  `assert_case_access`; a wallet in no case returns 200 empty/unscored.
* BYOK provider rows are per owner: list, enable switch and the active key
  (`enabled_provider_key(owner)`) are filtered by owner. The anonymous helper
  uses the deployment's `LLM_KEY_OWNER` (default seeded admin). Migration
  `0014_byok_owner_scope` attributes existing rows to their creator, or the
  seeded admin when empty.
* Dashboard `bridge_queue` takes `limit`/`offset`; correlations asks Postgres for
  shared node ids in one query; triage median groups the ledger once.
* The citizen case queue filters, orders and pages in Postgres (`db.page_cases`)
  instead of loading every case document and slicing it in Python.
* `dashboard/summary` and `/api/v1/vasp/directory` are documented non-case reads
  and write no audit row (P16-F03).
* A CSP header is set in `frontend/next.config.js`; `'unsafe-eval'` is added only
  in development, for Next's hot-reload runtime, and stays blocked in production.
  `frame-src 'self' blob:` lets the proof page show its generated PDF in an iframe.
* The unused `passlib[bcrypt]` requirement was removed.

## 11. Live environment and evidence persistence, 2026-12-23

* Evidence storage: migration `0016_evidence_blobs` adds the Postgres
  `evidence_blobs` table. Set `EVIDENCE_STORAGE=db` to write a DB copy at upload;
  the default is `disk`. Download and Section 63 export read disk first, then DB,
  and re-hash the bytes against `server_sha256` in both cases. Old disk-only rows
  keep the same 409 message when the disk file is missing. Neon free plan limit is
  0.5 GB in total; keep blobs small.
* Live Render environment variables set (verified on the Render dashboard,
  2026-12-24): `APP_ENV`, `AUDIT_HMAC_KEY`, `CORS_ORIGINS`,
  `CREDENTIAL_ENCRYPTION_KEY`, `DATABASE_URL`, `EVIDENCE_DIR`,
  `EVIDENCE_STORAGE`, `JWT_SECRET_KEY`, `WEB_CONCURRENCY`. Values are masked and
  not verified.
* Render variables **not** set (verified 2026-12-24): `DEMO_LOGIN_ENABLED`,
  `SEED_ADMIN_PASSWORD`, `SEED_AUDITOR_PASSWORD`, `SEED_CITIZEN_PASSWORD`,
  `ETHERSCAN_API_KEY`, `TRONGRID_API_KEY`, `BITQUERY_API_KEY`. Onchain address lookup
  works without any key: Ethereum uses Ethplorer public (`apiKey=freekey`, native
  plus token history), TRON uses TronGrid public with one Tronscan public backup
  call on a 429 or 5xx. Bitquery stays key-only (`no_key`). A saved or env key
  overrides the public source. Rate limits: at least 1 second between an
  adapter's own calls, no retry loop; HTTP 429 returns `error: "rate_limited"`.
  Responses carry a truthful `provider` and `key_source` (`public`, `env`,
  `stored`, or `none`).
* `EVIDENCE_STORAGE` is set on Render; whether its value is `db` or `disk` is
  masked and not verified. For the DB copy path a manual Render deploy is still
  needed after a commit that changes the upload path.
* Live database: Neon Postgres, project `qnetra`, AWS Singapore. Migrations ran
  through `0017_runtime_settings` (verified 2026-12-24).
* CI now sets throwaway `SEED_ADMIN_PASSWORD`, `SEED_AUDITOR_PASSWORD` and
  `SEED_CITIZEN_PASSWORD` values so the Postgres-backed route tests run instead
  of skipping on the login fixture.

## 12. Live defects and clean sweep, 2026-12-23

Changes from `e2da494` to this HEAD:

* `e2da494` citizen creator ownership: an unverified self-registered citizen reads
  and lists only cases whose complainant email and `created_by_email` both match
  the bearer email; `created_by_email` comes from the token only.
* `4e2876b` the citizen upload receipt carries the evidence `id`.
* `31bff59` a citizen owner may download own-case evidence through the staff route;
  the citizen case detail includes evidence metadata; `HIDDEN_CASE_KEYS` still
  hides upload and receipt token hashes.
* `604b265` the helpdesk receipt stores `server_sha256` (no browser-digest
  fallback) and the receipt page shows the evidence id.
* `193106f` sign-in and register wait up to 90 s (`LOGIN_TIMEOUT_MS`) for a Render
  cold start; the button shows a waking hint after 4 s; the demo-login route
  waits the same 90 s.
* `93adf45` `/api/demo-login` GET reports `{enabled}`; the login demo block shows
  only when enabled; the sandbox chip no longer shows on a live login page;
  `app/icon.svg` and `app/favicon.ico` replace the 404 `/favicon.ico`.
* `137e9e1` the VASP directory shows a real error with Retry instead of a bundled
  copy; dashboard compliance links and the graph rail no longer hardcode a seeded
  case id; the dead agency selector is removed from the command bar.
* `fbed60a` audit fixes: the investigate upload seal never shows the browser
  digest as the server digest; the command bar reads the flat
  `database_connected` health field; dependencies upgraded to FastAPI 0.168.4,
  Starlette 1.11.2, python-multipart 0.0.37, python-jose 3.5.0, pyasn1 0.6.5,
  python-dotenv 1.2.2 and pytest 9.0.3, with a cross-spawn override in the
  frontend dev tree. Remaining pip advisories (python-jose 3.5.0, ecdsa 0.19.2,
  pillow 13.0.0) have no fix and no reachable path in this app (HS256 only, no
  ECDSA, no Pillow image arithmetic).

Open items that need the Render/Vercel dashboard or a live walkthrough:

* Live backend `/health` answered `rpc_adapter: fallback_simulator`, graph off,
  database connected. CORS preflight allows only the production origin.
* Live routes answer for every frontend call except `PUT /api/v1/settings/providers/{provider}`
  returned 405 on the deployed build; the current local build has that route.
  A Render deploy of this HEAD is needed before the live check.
* Render env keys were verified on the dashboard on 2026-12-24 (see section
  11). Secret values stay masked and are not verified. Live rows were read
  through the live API (see section 15).
* Dependency advisory scan output is saved under `.vibebreaker/`: after the
  upgrades pip-audit reports 4 rows / 3 unique advisories in 3 packages (all
  no-fix, not reachable) and npm audit reports 0 vulnerabilities.

## 13. VibeBreaker fresh FULL audit, 2026-12-23

* Fresh FULL audit on `f6c7fc8`, then fixes in `fbed60a`. Raw passes and the
  report are under `.vibebreaker/` (git-ignored).
* Verdict after fixes: `SURVIVED*` with 0 CRITICAL, 0 HIGH, 0 open CONFIRMED
  findings, 0 open UNVERIFIED code items. UV-01 and UV-03 were closed on
  2026-12-24 (see section 15); one new CRITICAL advisory (python-jose
  CVE-2026-85394) is reported by Trivy and left open, not fixed.
* Checks after the fixes: ruff, ruff format, pyright basic and strict passed;
  pytest 244 passed, 1 skipped on a fresh DB; frontend typecheck, lint,
  vitest 90 passed (24 files), `next build`, knip clean, backend and frontend
  Docker builds passed.

## 14. LIVE/DEMO toggle, 2026-12-23

* The login page has one LIVE/DEMO switch. LIVE is the default and shows only
  real sign-in. DEMO reveals the demo block when the server switch is on; the
  real sign-in form stays usable in both modes.
* The server switch lives in the `runtime_settings` row `demo_login_enabled`
  (migration `0017_runtime_settings`). `GET /api/v1/auth/demo-mode` is public;
  `PUT /api/v1/auth/demo-mode` needs an admin token and writes an audit row.
  The default when no row exists is on, so the toggle works on live without a
  Render env change. `DEMO_LOGIN_ENABLED=1` and non-production still force on.
* `POST /api/v1/auth/demo-login` accepts only three mock accounts:
  `victim.demo@citizen.in` (Citizen), `demo.officer@demo.qnetra.in`
  (Demo Officer, not an admin role) and `demo.auditor@demo.qnetra.in`
  (Auditor, read-only). Real accounts such as `admin@cybernautics.in` are
  refused with 403 and keep using the real login path. Mock accounts get a
  random password so the real login route cannot sign them in.
* The Next `/api/demo-login` route no longer reads `DEMO_*_PASSWORD`. Its GET
  asks the API switch in production; its POST rate limits and forwards the demo
  email to the API route. Demo passwords are no longer needed anywhere.
* Tests: backend `test_demo_login.py` (8 cases across the parametrised run);
  frontend route, demo login and login page tests updated. Counting the full
  run at this HEAD: pytest 252 passed, 1 skipped; vitest 95 passed (24 files).

## 15. Clean-up, 2026-12-24

* UV-01 closed: Render dashboard facts recorded in section 11 (env keys set and
  not set, live DB Neon Postgres project `qnetra` AWS Singapore, migrations
  through `0017_runtime_settings`, keyless onchain fallback works). Secret
  values stay masked and are not verified.
* UV-03 closed: gitleaks, semgrep and Trivy ran on HEAD `25a1b4c`; raw output
  is in `.vibebreaker/raw/UV-03-*`. gitleaks: 0 leaks. semgrep: 0 findings
  (one parse warning on `backend/Dockerfile`). Trivy: 0 npm advisories, 1
  CRITICAL pip advisory (python-jose 3.5.0, CVE-2026-85394, no fixed version
  listed), 2 LOW misconfig warnings (no Dockerfile `HEALTHCHECK`). Nothing was
  fixed in that step.
* Demo/test row marking: migration `0018_demo_test_rows` adds `is_demo` to
  `users` and `cases` and backfills only demo/test rows. Live cases read from
  the live API: 19 total, 4 seeded (`CYB-2026-089`, `094`, `101`,
  `CP-CYBER-2026-001`) and 15 demo/test (`CYB-2026-102` to `CYB-2026-116`).
  Live rows get the mark when Render runs migration `0018_demo_test_rows`; the
  live user row count is not visible through the API and stays not verified.
* Test `backend/tests/test_demo_rows.py` runs the exact backfill SQL on a
  throwaway database and checks that real rows and the audit chain stay
  unchanged.
* Checks at this HEAD: ruff check and format passed; pyright basic and strict 0
  errors; pytest 253 passed, 1 skipped on a fresh database; frontend typecheck
  and lint passed (2 pre-existing hook warnings); vitest 95 passed (24 files);
  `next build` passed.

## 16. Claim-to-reality audit and fix wave, 2026-12-24

* Full claim table, statuses, proof and true speed numbers live in
  [`docs/CLAIM_AUDIT.md`](CLAIM_AUDIT.md).
* New engine `backend/app/case_intel.py`: pattern detection (mixer, bridge,
  sanctioned cluster, fan-out burst, peel chain, structuring, MAD amount
  outlier, circular flow), graph metrics (connected components, Brandes
  betweenness, shortest cash-out path preferring Mixer > SanctionedCluster >
  Bridge > Exchange, choke point), explainable wallet rules and case pre-solve.
  Wallet risk is now computed from the stored case graph (`case_graph_rules`):
  +20 mixer, +20 critical/sanctioned cluster, +15 bridge, +15 rapid fan-out;
  CP-CYBER-2026-001 `0xA7F367e92d11b890` = 70 CRITICAL with the four rule points.
* New route `GET /api/v1/cases/{case_id}/graph/analytics` (access-checked,
  audited `READ_GRAPH_INTEL`). The investigate page loads graph + analytics in
  parallel, auto-selects the choke point and renders the `GraphIntelligence`
  card. `AssistiveCoPilot` now shows the real agent pre-analysis.
* `/api/v1/officer/ai-agent/{case_id}` returns the deterministic engine output
  (`engine=deterministic_case_intel_v1`, `ai_used=false`, real patterns, risk,
  choke point, suggested action). Fixed fake text and false overlaps; cross-case
  correlation ignores citizen placeholder node ids (`VICTIM`, `SUSPECT_UPI`,
  `SUSPECT_WALLET`, `VASP`).
* Bank CSV auto-map: `ingest._detect_bank` maps SBI/HDFC/ICICI/Axis/PNB headers
  without a `bank` field (HDFC fixture: 400 before, 200 `rows=1` after). Tools
  page preview uses the same map and sends `bank`; added keyless on-chain lookup
  panel.
* Citizen triage text is built from the case graph (`triage_summary`), no fixed
  ICICI/Paytm text. Helpdesk hashes/uploads attachments in parallel. Dashboard
  loads summary + citizen count in parallel and labels the queue
  "Q-SAHAYAK PRE-TRIAGED". Narration numbers corrected.
* Section 63 PDF risk annexure computes the explainable wallet rules at export
  when no score is stored, and still prints UNSCORED when no rule fired.
* Dependency fix: `python-jose`/`ecdsa` removed, `PyJWT==2.15.1` in
  `backend/requirements.txt` and `backend/app/auth.py` (2.10.1 also carried
  advisories, so it was bumped to the current fixed release). Trivy on final
  HEAD: 0 pip CRITICAL/HIGH, 0 npm advisories, 2 LOW Dockerfile HEALTHCHECK;
  pip-audit leaves only `pillow 13.0.0` CVE-2026-137940 (no fix, pre-existing).
  Closes the python-jose CVE-2026-85394 finding on the next deploy.
* Verified locally on a fresh audit DB (`qnetra_audit_test`, 24 Dec 2026): see
  CLAIM_AUDIT.md for every HTTP status and timing. pytest: 261+ passed, 1
  skipped; frontend vitest 95 passed; next build passed. VibeBreaker FULL and
  Overseer were run on the final HEAD; verdicts in `.vibebreaker/FINAL_REPORT.md`
  and `overseer/reports/` (git-ignored).

## 17. Hunter wave 2 fixes and leftover closure, 2026-12-24

* Hunter rounds 1-3 found and fixed: hardcoded Neo4j seed password and the
  single-transaction seed failure on Neo4j 5; `main.py` `sys.path` insert that
  pointed at the repo root; `/health` graph status hardcoded off; negative and
  non-finite amounts accepted by `ingest` batch and citizen inline CSV; ingest
  batch evidence row committed before the case and audit row; read-only blob
  cleanup on Windows; dashboard KPIs computed from one page instead of server
  totals; tools page labelled CLEARED wallets UNSCORED and rejected a valid CSV
  without a UTR column; CommandBar treated enabled-but-unreachable Neo4j as up;
  Neo4j hop answers audited with `case_id="*"`; dispatch page labelled a local
  fallback draft as server-generated; citizen dispute email was generic and
  ignored clipboard failure. Tests live in `backend/tests/test_round5.py`,
  `backend/tests/test_round6.py` and the officer/citizen page tests.
* Neo4j optional path verified against a real `neo4j:5.15-community` Docker
  instance: `seed_neo4j.py` with `NEO4J_PASSWORD` seeded 9 nodes/edges in two
  transactions; backend with `QNETRA_USE_NEO4J=1` returned `/health`
  `graph={enabled:true,status:ok}`, `/api/hops/0xA7F367e92d11b890`
  `source=neo4j`, `/api/risk/...` 70 CRITICAL; default-off backend reports
  `graph={enabled:false,status:optional}` and hops `source=stored_exhibits`.
  Enabled but unreachable reports `status=unreachable` and reads fall back.
* Leftovers closed: both Dockerfiles now declare a `HEALTHCHECK` (Trivy DS-0026
  closed); `fetchGraphAnalytics` is used by the investigate page (knip clean for
  it); Dependabot branch `dependabot/pip/backend/backend-python-a143310603` (12
  grouped updates: uvicorn, pydantic, psycopg2-binary, neo4j, reportlab, pytz,
  sqlalchemy, alembic, pandas, python-dotenv, httpx, pytest) was re-applied onto
  current `requirements.txt` (PyJWT kept) and passed clean-venv `import app.main`
  plus full pytest on a fresh database.
* `pillow` advisory CVE-2026-137940 has no fixed release listed. `pillow 13.0.0`
  stays in the tree as a transitive `reportlab` dependency for image embedding;
  Q-Netra performs no Pillow image arithmetic and does not expose image upload
  to Pillow. Status: accepted risk, revisit when a fixed pillow is released.
* Sec 63 PDF preview browser check: clicked the dossier button in the built
  frontend (server PDF 55,301 bytes, dialog and blob iframe load, Download link
  present). The automated preview browser opens the PDF viewer shell but does
  not paint PDF pages, even for a standalone PDF, so text rendering was checked
  by rasterizing the same server PDF with MuPDF: page 1 has the case id, Part A,
  Part B, Annexure I digest and Annexures III-V, all legible; no app defect.
* Checks at this HEAD: ruff check/format clean (95 files formatted); pyright
  basic + strict 0 errors; vulture clean; full pytest on fresh DB `qnetra_final7`
  281 passed, 1 skipped; frontend `tsc --noEmit` clean, eslint 0 errors (2
  pre-existing hook warnings), vitest 106 passed in 24 files, knip clean, `next
  build` passed; clean-venv install from `requirements.txt` and `import app.main`
  OK; npm audit 0 vulnerabilities; pip-audit only `pillow` CVE-2026-137940;
  gitleaks 0 leaks; semgrep 242 rules on 220 files, 0 findings; trivy 0
  dependency vulnerabilities and 0 misconfigurations (DS-0026 closed).
* VibeBreaker FULL addendum 7 in `.vibebreaker/FINAL_REPORT.md`: `SURVIVED*`,
  no new findings; raw outputs `.vibebreaker/raw/FINAL5-*`. Overseer report
  `overseer/reports/oversee-20261225-0909.md`: all 3 checks PASS, score 9.5/10,
  verdict FIX FIRST with 0 blockers; 3 pre-existing heuristic majors were
  rejected (`/demo-login` is a public login route gated by demo mode; the
  frontend test finding is a string assertion on a fetch call, not a network
  request).

## 18. Hunter wave 3 fixes, voice guide and promise audit, 2026-12-25

- Commits after `fc8f86b` (branch `overhaul`, then pushed to `main`):
  `1db48dd` auth login/register return `name`; `e71a458` FastAPI 422 arrays
  formatted by `errorDetail`; `363ffbb` login stops retrying 401/429/422;
  `d0917fd` helpdesk multi-file bearer upload, 5-file/25 MB guard, Q-Sahayak chat
  attachments; `ada1eb6` receipt uses victim bank metadata and all evidence
  rows; `fa0d13d` investigate resets stale case state and labels failed graph
  analytics as unavailable; `e8b1a5f` Narrator on `my-cases`, `case-submitted`,
  `vasp-directory`, `dispatch`, `settings/api-keys`, case-neutral investigation
  narration, helpdesk wording, clipboard fallback `.txt`; `7d3b97c` README and
  `docs/CLAIM_AUDIT.md` corrected to the server-only Section 63 PDF rule (no
  offline HTML fallback added); `49e894f` strict JSDoc types and isolated
  clipboard test; `1a06311` demo-login test fetch assertion as regex.
- Hunter rounds: round 1 runtime/browser/API (11 findings), round 2
  promise-to-reality audit (5 findings), round 3 fresh-eyes pass (no new real
  defect). Every confirmed gap has a fix commit and a test. Report
  `reports/problem-hunter/2026-12-25.md` (git-ignored).
- Checks on code HEAD `1a06311`: ruff check/format clean (96 files); pyright
  basic and strict 0 errors; vulture clean; pytest on fresh DB
  `qnetra_wave4_final`: 283 passed, 1 skipped; clean venv from
  `backend/requirements.txt`: install OK, `import app.main` OK; frontend
  `tsc --noEmit` clean, `next lint` 0 errors (2 pre-existing hook warnings),
  vitest 118 passed in 25 files, knip clean, `next build` passed; gitleaks 0
  leaks; semgrep 242 rules on 220 files, 0 findings; trivy 0 dependency
  vulnerabilities and 0 misconfigurations; npm audit 0 vulnerabilities;
  pip-audit only `pillow 13.0.0 CVE-2026-137940` (no fix, accepted risk).
- Human test on local API `http://127.0.0.1:8011` (DB `qnetra_wave3`) and
  browser `http://127.0.0.1:3011`: demo LIVE->DEMO toggle and sandbox chip, demo
  citizen login, helpdesk with 2 CSV attachments (both 200), receipt
  `CYB-2026-105` with both evidence rows and HDFC fraud desk, Voice guide;
  audit-trail 200 `chain_verified=True` (8 entries), Sec 63 PDF 200 (55,477
  bytes), `/api/v1/audit/verify` 200 `verified=True` (65 rows), risk 70
  CRITICAL, hops 6 nodes/5 edges `stored_exhibits`, notice 200. Earlier pass
  covered signup/login, complaint submit, dashboard, investigate, Sec 63 PDF
  preview/download, dispatch notice, auditor read-only.
- VibeBreaker FULL addendum 8 in `.vibebreaker/FINAL_REPORT.md`: `SURVIVED*`,
  no new confirmed finding; raw outputs `.vibebreaker/raw/FINAL6-*`. Overseer
  report `overseer/reports/oversee-20261225-1041.md`: all 3 checks PASS, score
  9.9/10, verdict FIX FIRST with 0 blockers and 0 majors, 4 minors (2 FK index
  heuristics, 2 NotoSans TTF sizes).
- Open items: `pillow` CVE-2026-137940 (no fixed release); Render/Vercel
  deploy of this HEAD is not run and stays with Pranshu.

## 19. Fix wave 4 — real issues only, 2026-12-25

- Dependency security: `next` 15.5.29 → 15.5.31 and `eslint-config-next`
  15.5.31 in `frontend/package.json`/`package-lock.json` for the 15 December 2026
  Next.js security release (HIGH advisories patched in 15.5.31). The open
  Dependabot `frontend-npm` branch had bumped `eslint-config-next` but not
  `next`; its other four bumps were not security updates and were left out
  (`89a9841`). CI: `gitleaks-action` pin moved from the old v2 commit to v2.3.9
  from the open Dependabot branch (`33ae528`).
- README, CLAIM_AUDIT and `.env.example` corrected to live behaviour (`67e4dfc`):
  there is no client-side offline demo; demo sign-in is a server session from
  the API demo route and shows an error when the API is unreachable. Removed
  false claims of browser-side chain recomputation, a `demoRisk()` helper,
  `DEMO_CHAIN`/`DEMO_SUMMARY` and an offline demo in `lib/api.js`; synthetic rows
  point at `backend/app/store.py`, `docs/Demo_SBI_CyberFraud_Statement.csv` and
  `backend/app/vasp_intel.py`; wallet risk is listed as real
  (`backend/app/case_intel.py`). `.env.example` demo-login comment now matches
  the runtime switch; `.trivyignore` names Next.js 15.5.31.
- `/demo-login` (Overseer major) re-checked in live-mode terms: still public by
  design (it is the sign-in route). With demo mode off the API refuses with 403,
  the Next route passes the refusal through, and `GET /api/demo-login` reports
  `{enabled:false}`; `frontend/tests/demoLogin.test.js` matches source text with
  a regex and makes no fetch. No code change needed.
- Neo4j optional path re-verified on real `neo4j:5.15-community`: seed OK,
  `/health` `graph={enabled:true,status:ok}`, hops `source=neo4j` (9 nodes,
  8 edges, case CP-CYBER-2026-001), risk 70 from `case_graph_rules`; after
  stopping Neo4j, `/health` `graph={enabled:true,status:unreachable}` and hops
  fall back to `source=stored_exhibits` (6 nodes, 5 edges); default-off stays
  `graph={enabled:false,status:optional}`.
- `pillow` 13.0.0 CVE-2026-137940: upstream names 13.1.0 as the fix, PyPI still
  lists only 13.0.0 on 2026-12-25; accepted risk stays.
- Checks on code HEAD `67e4dfc`: ruff check/format clean (96 files); pyright
  basic + strict 0 errors; vulture clean; pytest fresh DB `qnetra_wave4_v2`:
  283 passed, 1 skipped; frontend `tsc --noEmit` clean, `next lint` 0 errors
  (2 pre-existing hook warnings), vitest 118 passed (25 files), knip clean,
  `next build` passed; gitleaks 0 leaks; semgrep 242 rules on 220 files,
  0 findings; trivy 0 dependency vulnerabilities and 0 misconfigurations;
  npm audit 0 vulnerabilities; pip-audit only `pillow 13.0.0 CVE-2026-137940`.
- VibeBreaker FULL addendum 9 in `.vibebreaker/FINAL_REPORT.md`: `SURVIVED*`,
  no new confirmed defect; raw outputs `.vibebreaker/raw/FINAL7-*`. Overseer
  report `overseer/reports/oversee-20261225-2201.md`: all 3 checks PASS, score
  9.9/10, 0 blockers, 0 majors, 4 minors; verdict FIX FIRST.
- Open items: Render/Vercel deploy of this wave is not run; `pillow`
  CVE-2026-137940 has no fixed release yet (13.1.0 is named upstream).

## 20. Overseer minors disposition, pillow recheck and pinned-set proof, 2026-12-25

- The 4 open minors from `oversee-20261225-2201.md` are dispositioned; none is
  a product defect and no code changed:
  - `backend/alembic/versions/0016_evidence_blobs.py:22` and
    `backend/app/models.py:157` ("foreign key with no visible index") are false
    positives. `evidence_id` is the primary key of `evidence_blobs`, and live
    Postgres proves the index: `pg_indexes` returns `evidence_blobs_pkey
    CREATE UNIQUE INDEX ... USING btree (evidence_id)`. The only read path is
    `session.get(EvidenceBlob, evidence_id)` (`backend/app/db.py:83`), a
    primary-key lookup, so the unindexed-join scan the heuristic fears cannot
    happen.
  - `backend/app/fonts/NotoSans-Bold.ttf` (575,740 B) and
    `NotoSans-Regular.ttf` (569,208 B) are required assets:
    `backend/app/routers/reporting.py:41-42` embeds both faces in every
    Section 63(4) PDF so the rupee sign and Latin text render. Subsetting to
    shrink the clone risks a missing glyph on arbitrary case text — a silent
    wrong court document, worse than a failed export. Not changed.
- `pillow` recheck: 13.1.0, the version upstream names as the CVE-2026-137940
  fix, is still not on PyPI (latest 13.0.0; the 13.1.0 endpoint 404s). The
  accepted risk stays; `pip-audit` still reports only this one row.
- Environment defect found and fixed: the venv predated the `989edbb` pin bump,
  so the wave-4 "283 passed" ran on reportlab 4.2.2, pydantic 2.9.2,
  sqlalchemy 2.0.32, httpx 0.27.2, uvicorn 0.30.6, alembic 1.13.2,
  pandas 2.2.2, neo4j 5.24.0, psycopg2-binary 2.9.9, pytest 9.0.3 and
  python-dotenv 1.2.2, not the pinned set. `pip install -r
  backend/requirements.txt` synced the venv, every check below ran on the pins,
  and a clean venv built from `backend/requirements.txt` installs and imports
  `app.main` (IMPORT_OK). Production was never exposed: the Dockerfile has
  always installed from `requirements.txt`.
- Checks on code HEAD `3419f83` with the pinned set: ruff check/format clean
  (96 files); pyright basic + strict 0 errors; pytest fresh DB
  `qnetra_wave5_v1`: 283 passed, 1 skipped; frontend `tsc --noEmit` clean,
  `next lint` 0 errors (2 pre-existing hook warnings), vitest 118 passed
  (25 files), `next build` passed; pip-audit only `pillow 13.0.0
  CVE-2026-137940` (no fix listed).
- Overseer invocation note: `oversee-20261225-2237.md` records the failure mode
  of a plain run — it inherits `.env` and hits the dev DB `qnetra_dev`, whose
  admin password is the operator's, not the fixture `Admin@123`
  (`tests/conftest.py:10` sets `SEED_ADMIN_PASSWORD` only for pytest), so
  fixture logins get 401 and the login limiter returns 429. With the
  documented fresh-DB invocation the report `oversee-20261225-2242.md` is all
  3 checks PASS, 9.9/10, 0 blockers, 0 majors, the same 4 dispositioned
  minors, verdict FIX FIRST.
- Neo4j optional path re-verified on the pinned driver 5.28.8 with a throwaway
  `neo4j:5.15-community` container: seed OK, `/health`
  `graph={enabled:true,status:ok}`, `hops source=neo4j` (4 nodes, 3 edges);
  after stopping the container `/health` `graph={enabled:true,
  status:unreachable}` and hops fell back to `source=stored_exhibits`
  (3 nodes, 2 edges). Raw output `.vibebreaker/raw/FINAL8-neo4j-live.txt`.
- VibeBreaker FULL addendum 10 in `.vibebreaker/FINAL_REPORT.md`: `SURVIVED*`,
  0 confirmed findings on the changed surface (passes 04, 14, 15, 19, 20;
  DIFF — no product code change); raw outputs `.vibebreaker/raw/FINAL8-*`.
  Its one actionable UNVERIFIED (Neo4j on driver 5.28.8) is closed by the live
  run above.
- Open items: Render/Vercel deploy of this wave is not run; `pillow`
  CVE-2026-137940 has no fixed release yet (13.1.0 is named upstream; PyPI
  rechecked 2026-12-25).

## 21. Fix wave 6 — round-7 adversarial audit, 2026-12-26

A fresh adversarial audit confirmed five issues; each has one fix commit and
runtime tests (no source greps). Branch `overhaul`, commits after `0804d66`:

- `19b7907` demo isolation (CRITICAL). Production `POST /api/v1/auth/demo-login`
  defaulted on and no route read `is_demo`, so the demo officer (agency "Cyber
  Cell Chandigarh", the intake unit) read every real case with complainant PII.
  `demo_login_enabled` now returns false in production when no
  `runtime_settings` row exists; an explicit row or `DEMO_LOGIN_ENABLED=1`
  still switches it on for the Jan 10-12 showcase. Demo sessions page and read
  `is_demo` rows only (`page_cases` demo filter, `assert_case_access` via the
  new `case_is_demo`), real sessions never see demo rows, and every write path
  refuses demo accounts through shared guards (`require_writer`,
  `refuse_demo`, `_filed_by`) — mock account rows are marked `is_demo` at seed
  and repair. `test_demo_isolation.py` (5 runtime tests on a live client):
  production default refuses sign-in; a minted demo token gets 403 on read and
  write of a real case; with the switch on, the demo case reads 200 and every
  write (notice, ingest, export, filing, upload, dilution) is 403; a real
  officer never sees the demo row; the env override forces the demo on.
- `27dbf3e` auditor oversight reads (HIGH). `assert_case_access` applied the
  unit check to read-only roles, so the FIU-IND auditor could not read any
  intake case. Oversight roles (auditor, compliance auditor) are exempt on
  reads; every mutating call site now passes `write=True`
  (citizen upload, generate-notice, sec63 export, analyze, ingest batch and
  webhook, dilution, known-good) so the unit check stays for all roles there.
  `test_oversight_access.py`: auditor reads an intake case 200 (detail, audit
  trail, queue); its writes stay 403; a foreign writer stays 403 on read and
  write.
- `33cfc4f` Section 63 hosting region (HIGH). The certificate printed "hosted
  within the territory of India" from an env default while the live database is
  Neon Postgres (AWS Singapore). `HOSTING_LOCATION` has no default: set, the
  certificate prints the operator's region as configured; unset, it prints
  "no claim about where the data is hosted". README header, architecture
  diagram and the localisation row now state the live shape (Render API,
  Vercel frontend, Neon Singapore database); `DEPLOY.md` and
  `DEPLOY_READINESS.md` gained the `HOSTING_LOCATION` row and the Neon
  Singapore database reality. No database was moved.
  `test_sec63_hosting_region.py`: unset region → no "India" anywhere on the
  certificate; a set region is printed verbatim.
- `19057c3` anonymous-victim lockout message (MEDIUM). Registration never
  verifies an email and no verification flow exists, so the 403 "Verify this
  email address" sent the victim chasing a step the product cannot offer. The
  refusal now points only at the receipt token issued at filing; asserted in
  `test_citizen_creator_access.py`.
- `39d450f` /health RPC truth (MEDIUM). `/health` hardcoded
  `rpc_adapter: "fallback_simulator"` although the adapters are real HTTP
  calls. The route resolves the configured key per provider
  (`resolve_chain_key`, no key value ever reported) and answers with the
  adapter that would serve each chain; `/health/details` carries the per-chain
  state. The frontend RPC pill is green only when a real source is named.
  Dead `ALCHEMY_RPC_URL` removed from config, `.env.example` and `DEPLOY.md`;
  the new dummy test key is allowlisted in `.gitleaks.toml` exactly like the
  existing chain-key dummy. `test_health_rpc_adapters.py` (3 tests).
- Docs kept true in the same changes: `SPEC.md`/`ARCHITECTURE.md` demo-mode
  sentences, `.env.example` and `DEPLOY.md` demo rows; README demo paragraph
  corrected below.

VibeBreaker Addendum 11 (DIFF re-audit over the five commits) first returned
**FIX BEFORE SHIP** with three confirmed defects in the new code itself; each
got one fix commit and a runtime test, and the Pass-20 re-verification
postscript closes all three:

- `7502d62` (P03-F01, CONFIRMED HIGH) — `/api/v1/dashboard/summary` and
  `/dashboard/access-report` read unfiltered `list_cases`, so a demo session
  listed real case ids, titles and officer emails, and a real officer's totals
  counted demo rows. `list_cases(demo=...)` filters on the row mark; the
  summary scopes every aggregate and the queue to the caller's mark; the
  access report keeps rows whose demo membership equals the caller's mark, so
  a demo session also loses the global `*` ledger rows naming real officers.
  Test: `test_dashboard_summary_and_access_report_are_demo_scoped`.
- `3e1a0cc` (P02-F01, CONFIRMED MEDIUM) — the `.demo.` substring guard
  captured real registrations such as `rahul.demo.sharma@gmail.com`, who could
  sign in but never file, list or read a case. `is_demo_account` now matches
  the users row `is_demo` mark or one of the three exact mock addresses (which
  still catches a pre-migration-0018 live row); a drift test pins the guard's
  address set to the login route's account map and a runtime test proves a
  real `demo`-containing address registers, files and reads like any citizen.
- `07946ed` (P14-F01, CONFIRMED LOW) — with a stored chain key that cannot be
  decrypted (missing/rotated `CREDENTIAL_ENCRYPTION_KEY`), the real on-chain
  route fails before any public fallback while `/health` still answered
  `ethplorer(public)`. The failing provider is now reported with mode
  `error` and left out of the pill string; all-broken reads `none`.
  Test: `test_an_unreadable_stored_key_is_reported_not_faked`.

Postscript verdict: **`SURVIVED*`** — 0 of 3 remaining confirmed, no new
findings. UNVERIFIED (operator items, not code): the live Render deploy of
this HEAD (`HOSTING_LOCATION` set? live `/health` + demo-mode state), and the
live Neon `runtime_settings.demo_login_enabled` row — a leftover `1` from the
pre-fix era keeps demo sign-in ON after the deploy until an admin writes `0`,
so check it before the Jan 10-12 showcase.

Checks on code HEAD `07946ed`, all on a fresh venv built from
`backend/requirements.txt` (the stale `.venv` was replaced; all 18 pins exact):

- ruff check clean; ruff format --check clean (ruff 0.7.4, the formatter
  generation the tree was formatted with; 0.9+ wants to join two implicit
  string concatenations in pre-existing test files, unchanged here).
- pyright basic 0 errors; pyright strict (`pyright-strict.json`) 0 errors.
- pytest on fresh DB `qnetra_wave6_v4`: 300 passed, 1 skipped (the same
  container-name skip in `test_wave3_integration.py`). +17 tests over wave 5:
  5+3 demo isolation (incl. dashboard scope, drift guard, real-address
  guard), 3 oversight, 2 region, 4 health (incl. unreadable-key), plus the
  message assertion in the existing creator-access module.
- frontend `tsc --noEmit` clean; `next lint` 0 errors (2 pre-existing hook
  warnings); vitest 120 passed in 25 files; `next build` passed.
- gitleaks 0 leaks; semgrep 0 findings (2 Dockerfile parse warnings, the
  pre-existing class); trivy 0 dependency vulnerabilities, 0 misconfigurations;
  npm audit 0; pip-audit only `pillow 13.0.0 CVE-2026-137940` (no fix listed,
  accepted risk).
- Overseer on fresh DB `qnetra_wave6_v5`
  (`overseer/reports/oversee-20261226-0045.md`): frontend typecheck PASS,
  frontend lint PASS, backend pytest PASS; score 9.9/10, 0 blockers, 0 majors,
  the same 4 dispositioned minors (2 FK-index false positives, 2 required
  NotoSans fonts); verdict FIX FIRST.
- VibeBreaker raw outputs `.vibebreaker/raw/FINAL9-*`, Addendum 11 and its
  postscript in `.vibebreaker/FINAL_REPORT.md` (git-ignored).
- Open items: Render/Vercel deploy of this wave is not run (Pranshu decides);
  on the live deployment the operator must set `HOSTING_LOCATION` (or accept
  certificates with no region claim), check the leftover
  `runtime_settings.demo_login_enabled` row, and turn demo sign-in on
  explicitly for the Jan 10-12 showcase; `pillow` CVE-2026-137940 still has no
  fixed release.

## 22. Round 7 — external anchor witness and ledger wording, 2026-12-26

The last open high-value audit finding (finding 6): the audit chain and its
anchors live in the same Postgres as the evidence, so anyone who can write to
the database could rewrite a row, its digest and its anchor together and the
in-app verify would still pass.

- `scripts/anchor_witness.py` (run with the repository venv) closes that gap
  outside the database. `export` writes one JSON witness record per UTC day:
  the day's anchor sequence range, count, one leaf digest per anchor, the
  Merkle root and a record digest. `verify` recomputes the day from the
  current database and prints PASS or FAIL with the diverging sequence and
  digest, naming missing, changed and extra rows separately. Exit codes: 0
  export/PASS, 1 verification FAIL, 2 usage/config error (bad arguments,
  malformed or future date, missing `ANCHOR_SINK_TOKEN`, unreadable record,
  unreachable database). The token comes only from the environment, is never
  printed and gates export only; the tool runs SELECTs and sends nothing to
  any third-party service — publishing the record off-box is the operator's
  job. The design, the exact hashed bytes with a worked example, and the daily
  cron and Windows Task Scheduler schedules are in `docs/ANCHOR_WITNESS.md`.
- Honest limits (also stated in the doc): the witness detects DB-only
  tampering after the day's publication; it cannot detect tampering before the
  first publication, it cannot protect a record stored where the database
  writer can also write, and an attacker holding the database, the token and
  the record store together could re-export a matching record — the bar moves
  from one database write to three separate compromises. It is a witness, not
  a cryptographic notary.
- `backend/tests/test_anchor_witness.py` (9 tests) runs the real CLI as a
  subprocess on throwaway databases, never dev data: export then verify PASS
  with a byte-identical repeat export and leaf digests recomputed from the
  documented line format; the day's Merkle root is pinned to a hand-computed
  constant so a consistent bug in the pairwise rule cannot pass every test; a
  rewritten anchor FAILs at its sequence with both digests; a deleted anchor is
  reported missing and an inserted one extra; a modified record file FAILs on
  its own digest; an empty day exports count 0 with the empty root and
  verifies; `--stdout` is byte-identical to `--out`; the exit-2 usage paths
  (malformed date, future date, unreadable record, date disagreement) print
  one clear line and never a PASS or FAIL; export without `ANCHOR_SINK_TOKEN`
  refuses with exit 2, one clear line, no traceback and no file written.
- Frontend wording fix from the VibeBreaker run: with no case selected the
  officer ledger (`frontend/components/organs/AuditTrailTable.jsx`) claimed
  "No entries" / "No audit entries are recorded" / "No evidence files are
  stored". It now says "No case selected", "Select a case to read its audit
  trail." and "Select a case to see its stored evidence files." Wording only —
  behaviour, API calls and props unchanged; one new page test pins it.
- Checks at this HEAD: ruff check backend clean and ruff format --check clean
  (backend/app + backend/tests, 101 files; `scripts/anchor_witness.py` also
  passes ruff check and ruff format at the backend line length, though
  scripts/ is outside the enforced paths); pyright basic and strict 0 errors;
  pytest on fresh DB `qnetra_round7_work`: 309 passed, 1 skipped (the same
  container-name skip in `test_wave3_integration.py`; +9 anchor-witness tests
  over wave 6); frontend typecheck clean, `next lint` 0 errors (2 pre-existing
  hook warnings), vitest 125 passed in 26 files (+1), `next build` passed;
  gitleaks with the repo config: 0 leaks.
- The read-only auditor (`docs/agents/auditor.md`) reviewed the full diff and
  re-ran the covering checks: no blockers, no majors, three minors — all three
  closed in this change (the `leaf_digest` comment, the Merkle-root constant
  pin plus the `--stdout` and exit-2 tests, and the internal-error exit-2
  behaviour now stated in `docs/ANCHOR_WITNESS.md`). Its psycopg2 judgment:
  acceptable — an existing dependency, stated plainly in the script and the
  doc.
- Open items: the daily export schedule is documented but not installed on any
  box — creating the cron entry or Task Scheduler task is a deploy-time
  operator step; days before an operator's first export stay unwitnessed;
  Render/Vercel deploys remain with Pranshu.

## 17. Risk scoring that works for any case, 2026-12-26

* `score_wallet` now combines the four role rules (mixer, critical/sanctioned
  cluster, bridge, rapid fan-out) with ratio-based flow rules: share of the
  victim's traced funds moved out, distance from the victim, pass-through,
  speed after victim receipt, choke-point role and split-and-merge layering.
  No factor uses an absolute coin amount, address, case name or transaction
  hash; flows below 1% of the victim's traced funds are not material, so dust
  stays LOW. Factor table, thresholds and reasons: `docs/RISK_SCORING.md`.
* Labels: router or swap round-trips are now `round_trip` "Round-trip flow
  (normal routing by itself)", the single-file chain is "Pass-through chain",
  and only a 3+ split that later merges is `split_merge_layering` "Layering
  (split then merge)". A hop means an address in the chain; an edge means one
  transfer. API, UI and the Section 63 PDF use the same wording.
* `analyze_case` no longer adds a "Layering depth" score from the edge count;
  the case score is the pattern points plus the worst wallet rule score.
* New `backend/tests/test_risk_scoring.py` covers the scenario spread (dust,
  single small, moderate retail, large theft, exchange hack, split-and-merge
  layering, router round-trip, pass-through), monotonic checks for funds moved
  out and distance from the victim, missing/zero amounts, the router label and
  hop/edge wording.
* WazirX local check (`WI-2024-0718-WAZIRX`, local `qnetra_dev` only): the
  attacker address moved from 15/100 LOW to 35/100 ELEVATED (rapid fan-out,
  pass-through, choke-point role). It does not reach HIGH because the stored
  graph has no edge from the victim wallet to the attacker wallet and no
  victim outflow in ETH, so the victim-relative factors have no data. No
  special case was added for it.
* Amount units were closed in section 20: node amounts now store `amount`,
  `asset` and `decimals`, and case totals are per asset under `totals`. The
  risk engine still reads edge `asset` and `amount` directly.

## 18. Money trail: person records and fiat cash-out hops, 2026-12-27

* Migration `0019_cashout_trail` adds two first-class case tables.
  `case_persons` holds a person/suspect record with Indian FIR fields: name,
  aliases, phones, UPI IDs, bank account, IFSC, PAN, role (suspect, mule,
  buyer, exchange), FIR or complaint reference, notes, and links to graph
  wallets/accounts (`linked_node_ids`) and transactions (`linked_edge_ids`).
  `cashout_hops` holds one fiat-side transfer from account/UPI to P2P buyer or
  mule to exchange/wallet: from/to party, optional node and person links,
  amount with one currency unit (default INR), date, required source reference
  (statement row, UTR or txn id), optional exhibit link, and `previous_hop_id`
  to keep the trail linked end to end.
* New routes in `routers/cashout.py`, registered in `main.py`: list/create
  persons, patch a person (including links), create a cash-out hop, and read
  the ordered trail (`GET /api/v1/cases/{id}/cashout-hops`) with
  `chain_linked`, `breaks` and `totals_by_currency`. Links are checked against
  the case graph, case person rows, case exhibits and case hops; unknown ids
  are refused with 400. Each write adds an audit row in the same transaction
  (`PERSON_CREATED`, `PERSON_UPDATED`, `CASHOUT_HOP_CREATED`); reads audit
  `READ_PERSONS` and `READ_CASHOUT_TRAIL`.
* Risk scoring stays scale-free: a wallet linked to a `suspect`, `mule` or
  `buyer` person adds only the supportive `person_link` +5 rule; an `exchange`
  person adds nothing; +5 alone cannot reach ELEVATED (20). `score_wallet`,
  `graph_metrics` and `analyze_case` accept optional `persons`; the risk,
  analytics, analyze, officer agent and Section 63 PDF routes pass the case's
  person records, so every path gives one answer.
* New `docs/MONEY_TRAIL.md` shows the full victim bank/UPI to exchange/wallet
  flow, the fields, the routes and the limits. SPEC, ARCHITECTURE and
  RISK_SCORING are updated.
* New `backend/tests/test_cashout_trail.py` (4 tests): person FIR fields and
  links with role/link validation and auditor refusal; four-hop victim to
  wallet trail with evidence link, person links, ordered references, totals and
  audit rows; trail break/fork/cycle handling; supportive-only scoring. Unit
  mismatch (`amount_usdt`/`total_usdt`) was closed in section 20; hop records
  keep their own amount and currency.

## 19. Scam pattern library as supportive signals, 2026-12-27

* New data file `backend/app/data/scam_patterns.json` holds seven plain-field
  patterns (id, name, description, tactic tags, facts/thresholds, weight 2
  each): many small inbound credits, rapid pass-through to a UPI ID, mule
  accounts under different names, new account receiving a big amount, round
  amounts just under a limit, failed attempts then a success, and rapid linked
  cash-out hops. No real case, name, UPI ID, account or hash is stored.
* New `backend/app/scam_patterns.py` loads the file, matches the case graph,
  person records and cash-out hops, and returns only patterns with the exact
  evidence row/field (`kind`, `id`, `field`, `value`). The total weight is
  capped at 10 (`cap` in the data file), below the ELEVATED floor of 20; a case
  with no match gets 0 points, and pattern matches alone can never move a case
  out of LOW or decide HIGH/CRITICAL.
* `score_wallet` adds the capped `Scam pattern support` rule and returns
  `scam_patterns`; `graph_metrics`, `analyze_case`, the risk API, the analyze
  and officer agent responses, the analytics route and the Section 63
  `case_risk` path all pass case persons and cash-out hops, so every output
  carries the same matches, weight and evidence. `AnalysisResult` now includes
  `scam_patterns`. `docs/SCAM_PATTERNS.md` is new; `docs/RISK_SCORING.md` and
  this section are updated.
* New `backend/tests/test_scam_patterns.py` (7 tests): library fields and safe
  cap; each of the seven patterns matches with concrete evidence; plain case
  has no match and no points; all-patterns case is capped at 10 and stays LOW
  below ELEVATED; analyze response stays LOW and carries matches; Section 63
  case_risk matches the risk answer; `/api/risk/{wallet}` and
  `/api/v1/analyze/{case_id}` show the matched pattern name, weight and
  evidence.

## 20. Transfer status and one amount unit per stored value, 2026-12-27

* CSV intake (`POST /api/v1/ingest/batch`), the webhook and the citizen inline
  CSV read a `status` column (for example `success`, `failed`, `pending`),
  lowercase it and store it on the edge as `status`. `Edge` now exposes
  `status` and `decimals`; the citizen intake nodes and edges also store them.
  The edge id digest includes the status, so two attempts with the same
  source, target, amount, asset and time stay separate rows.
* `failed_attempts_then_success` now reads only the stored edge `status` field.
  The `metadata.status` fallback is gone, so the pattern fires from real case
  data and never from a guessed or side-channel field. Evidence keeps the
  edge id, field and value for each failed and successful row.
* Amount unit honesty: node amounts are now `amount`, `asset` and `decimals`
  (one value with its own unit; `INR` 2, `USDT` 6, unknown asset `null`).
  Edges store `decimals`. Case totals are `totals` per asset
  (`{"INR": {"amount": ..., "decimals": 2}}`). `amount_inr`, `amount_usdt`,
  `total_inr` and `total_usdt` are removed from the stored case document and
  from the API, so no two names describe one amount.
* Migration `0020_amount_units_status` rewrites existing `cases.data`
  documents: old node amount fields, totals and edge fields are converted and
  missing edge `decimals`/`status` are filled. Downgrade restores the old
  names. The complaint form field `amount_inr` and the complaint-level
  `amount_inr` on a citizen case stay as they are: that is the declared INR
  loss, not a graph node amount.
* API changes: `/api/v1/cases/{id}/graph` and `/api/hops/{wallet}` edges carry
  `status` and `decimals`; nodes carry `amount`, `asset` and `decimals`.
  `GET /api/v1/dashboard/summary` returns `traced_totals` per asset and each
  bridge queue row returns `totals` per asset instead of `total_inr`/
  `total_usdt`. The Section 94 notice lists traced totals per asset.
* UI: the officer dashboard reads `totals` and `traced_totals`; the timeline
  organ reads `node.amount` and `node.asset`. Frontend tests updated.
* Docs updated: SPEC (with the full CSV column table), ARCHITECTURE,
  RISK_SCORING, MONEY_TRAIL, SCAM_PATTERNS and this section.
* Tests: new `backend/tests/test_transfer_status.py` (stored status only;
  CSV failed then success on one account pair reaches the edge API and the
  risk output with evidence); `test_scam_patterns.py`,
  `test_citizen_amounts.py`, `test_round4.py` and `test_router_contracts.py`
  updated for the new fields.

## 21. Money trail tab on the case screen, 2026-12-27

* The case detail screen (`/officer/investigate/[caseId]`) has a `Graph` tab and
  a `Money trail` tab; Graph stays the default, so existing screen behaviour is
  unchanged. The Money trail tab is read only.
* `frontend/components/organs/MoneyTrailPanel.jsx` shows four blocks:
  person records (name, role, phone, UPI ID, bank account and IFSC masked to
  the last four characters, FIR or complaint reference, linked wallet count);
  the ordered cash-out trail from `GET /api/v1/cases/{id}/cashout-hops` with a
  break marker and reason where the chain is not linked; scam pattern matches
  (name, weight, evidence) with the lead-only wording; and per-asset totals
  with their decimals. Every read has loading, error with Retry and a plain
  empty state.
* The transaction list (`TimelineOrgan`) shows transfer status `success`,
  `failed` or `pending` from the edge `status` field and stays blank for an
  unknown or missing status.
* Backend read routes extended for this screen: `GET /api/v1/cases/{id}/graph`
  now returns the case per-asset `totals`; `graph_metrics` and
  `GET /api/v1/cases/{id}/graph/analytics` now return `scam_patterns` from the
  same staff route (no writer-only call). No new route, table or dependency.
* New tests: `frontend/tests/organs/moneyTrailPanel.test.jsx` (loading, full
  data with masks, break marker, patterns and totals, empty states, error with
  Retry), `frontend/tests/organs/timelineOrgan.test.jsx` (known and unknown
  transfer status), and one tab test in
  `frontend/tests/pages/officer-investigate.page.test.jsx`; backend
  `test_intel_api.py` checks `totals` on the graph route and `scam_patterns`
  on the analytics route.

## 22. Editable Money trail and visual review, 2026-12-27

* The Money trail tab now adds and edits the records in place. Person records
  have an inline form for name, role, phone, UPI ID, bank account, IFSC, FIR or
  complaint reference and notes; cash-out hops have an inline form for from, to,
  amount, currency, date, source reference and optional person, node and
  previous-hop links. Both have Edit and Delete; Delete needs a Confirm click
  first. The client checks the same required fields and length limits as the
  API and shows the API error message in plain text inside the form. After a
  save or delete the panel reloads the person records and trail, and the page
  reloads case totals and graph intelligence without leaving the tab.
* New backend routes in `routers/cashout.py`: `PATCH` and `DELETE` for a
  cash-out hop, and `DELETE` for a person record. Deleting a hop that a later
  hop names leaves a named chain break. Deleting a person record that a hop
  links to is refused with HTTP 400 until the link is cleared. Person `PATCH`
  now clears an optional field when it receives null. Audits:
  `CASHOUT_HOP_UPDATED`, `CASHOUT_HOP_DELETED`, `PERSON_DELETED`.
* Frontend API client helpers: `createCasePerson`, `updateCasePerson`,
  `deleteCasePerson`, `createCaseCashoutHop`, `updateCaseCashoutHop`,
  `deleteCaseCashoutHop`. No new dependency.
* Visual review in a real browser against the dev DB with a local test officer
  and two made-up cases: one with 3 persons, 4 hops with one chain break, 2
  pattern matches and 2 assets, and one empty case. Screenshots at 1366 px and
  390 px are saved in `D:/Q-Netra-Live/ui-review/after/` (not in git).
* Fixes from the screenshots: below 640 px the person and cash-out tables
  scrolled sideways and pushed Edit/Delete off screen; they now show as stacked
  record cards with the actions on top. The fixed legal-disclaimer footer clear
  of the 48 px left rail below 640 px no longer cuts its first word
  (`DemoOverlay.jsx`).
* Tests: `frontend/tests/organs/moneyTrailPanel.test.jsx` adds add, validation,
  API error, edit, confirmed delete, add hop with links, hop amount check and
  hop edit/delete (12 tests); backend   `test_cashout_trail.py` adds
  `test_hop_update_delete_and_person_delete`; SPEC and MONEY_TRAIL updated.

## 23. Mobile fixes on the other officer and citizen screens, 2026-12-27

* Browser review at 1366 px and 390 px against `qnetra_dev` (test officer,
  test citizen, made-up cases, login screen). No browser console errors on any
  screen. Desktop looks were left unchanged.
* `CommandBar.jsx`: below 640 px the global search field takes its own full-width
  row last, so the placeholder and a typed case id are no longer clipped by the
  status pills.
* `app/officer/dashboard/page.jsx`: below 640 px the Unified Case Queue shows
  stacked record cards (case id, title, risk, submission badge, volume, SLA,
  and the Launch Investigation and Dispatch buttons) instead of a wide
  side-scrolling table. The Add sample transfer button and the queue search and
  sort row now fit the narrow width.
* `lib/useNarrowScreen.js`: one shared 640 px media-query hook used by the
  dashboard queue and the Money trail panel.
* Money trail forms: Escape closes the open person or hop form when no save is
  in flight. Focus returns to the button that opened the form after Cancel,
  Escape or a successful save (the row Edit button when it is still mounted,
  otherwise the card Add button). Enter in a field submits through the form's
  Save button. `Button` accepts an optional `id` for that focus fallback.
* The header logo and status pills keep their width and wrap cleanly instead of
  overlapping; the long chain-verification badge on the Graph tab wraps inside
  the audit ledger card instead of clipping, and the queue search field keeps
  its full placeholder on a phone.
* Screens reviewed: login, officer dashboard and case queue, case detail Graph
  tab, citizen My Cases list, citizen acknowledgement receipt. Before and after
  screenshots are in `D:/Q-Netra-Live/ui-review/after/` (not in git).

## 24. Mobile Graph order and audit snapshot fix, 2026-12-27

* `app/officer/investigate/[caseId]/page.jsx`: below 640 px the Graph tab
  shows the graph canvas first (`order-1`), then the left panel (Narrator,
  Attach evidence, audit ledger) and then the right panel, using CSS order only.
  At 1024 px and wider the three-column grid is unchanged. The audit ledger and
  the merged timeline are folded into a summary row with a count ("Audit
  ledger, 187 entries", "Timeline, 9 events"). One tap opens the list; a second
  tap closes it. The page reads the audit trail on a narrow screen so the count
  and the chain verdict show while the ledger is folded. Desktop still shows the
  full ledger with no fold row.
* `backend/app/db.py`: new `load_audit_ledger()` reads the audit rows and the
  chain anchors in one session under a shared Postgres advisory lock on
  `AUDIT_CHAIN_LOCK_KEY`. The writer already commits a row and its anchor
  together under the exclusive lock. Reading the two tables in two sessions let
  a concurrent write land between the reads, so the anchor count was one ahead
  of the ledger and the verifier reported the chain as not verified even though
  no row was altered. `cases.py` (`audit-trail`), `audit_verify.py`
  (`/api/v1/audit/verify`) and `reporting.py` (Sec 63 check) now use the single
  snapshot. Verification rules and stored rows are unchanged.
* The red badge seen in round 13 was this read race: rows written around
  18:12-18:13 UTC on 2026-12-27 (for example sequences 1759 and 1760,
  `READ_AUDIT_TRAIL` then `READ_RISK`, 161 ms apart) landed while the page read
  the ledger and then the anchors. All stored rows and anchors verify; no seed
  or chain data was restored or rewritten.
* Tests: `backend/tests/test_audit_verify.py` adds
  `test_verify_route_survives_an_audit_append_between_the_two_reads`, which
  fails on the old two-session read (`verified` false) and passes on the single
  snapshot. `frontend/tests/pages/officer-investigate.page.test.jsx` adds a
  390 px test for canvas order, fold counts, and open/close taps.
* Screenshots at 390 px and 1366 px are in `D:/Q-Netra-Live/ui-review/after/`
  (`round14-*`, not in git).

## 25. Final gate round on d48ebe1, VibeBreaker FULL and Overseer, 2026-12-29

* Starting state: `main = origin/main = origin/overhaul = d48ebe1`, tree clean. Full gate ran on `d48ebe1`; nothing is deployed from here, so the live backend stays on build `458dc3b`.
* VibeBreaker FULL audit on `d48ebe1` (npx vibebreaker 0.2.1 `init`, `doctor`, `prompt`; raw passes `.vibebreaker/raw/01-*.md` .. `20-*.md`, HEAD marker `FINAL12-HEAD.txt`, scanners `FINAL12-*`, final report `.vibebreaker/FINAL_REPORT.md`). Verdict **`SURVIVED*`**: 0 CRITICAL, 0 HIGH, 4 CONFIRMED LOW, 1 UNVERIFIED (operator deployment state), 6 rejected candidates. All four confirmed findings were fixed after Pass 20, each with a test that fails on `d48ebe1` and passes on the fix:
  - P13-F01 `e1e352a`: `trace_cashout_hops` reported a fork branch and its children as "cycle in previous hop links". It now walks each fork branch after the one fork report and only labels real cycles. Test `test_fork_branches_are_ordered_and_never_called_a_cycle`.
  - P17-F01 `e1e352a`: whitespace-only person name and hop from/to/currency/source reference passed `min_length=1` and were stored blank. `_required_text` now trims and refuses empty with 400 on create and update. Test `test_blank_required_person_and_hop_fields_are_refused`.
  - P18-F01 `a2ba252`: known-good exclusion compared wallet addresses case-sensitively while wallet lookup is case-insensitive. Risk, Section 63 certificate and the clearing dedupe now compare lower case. Test `test_known_good_exclusion_matches_the_wallet_in_any_letter_case`.
  - P19-F01 `e85da67`: the backup/restore integration test hardcoded `q-netra-postgres-1` and skipped on local Docker Postgres. `_postgres_container()` now reads `POSTGRES_CONTAINER` or picks a running postgres container and passes it to the scripts; the test runs and passes on local `overhaul-postgres-1`. Test `test_backup_then_restore_into_a_scratch_database`.
  - `bd7efe6` was the format and type-check follow-up for the same change.
* Open items checked:
  - The 1 skipped test was the backup/restore test in `test_wave3_integration.py`, not a Neo4j path. It now runs on the local Docker Postgres setup; full pytest has 0 skipped.
  - `pillow` 13.0.0 CVE-2026-137940 still has no fixed release (pip-audit 2026-12-29 reports only this row); accepted risk stays documented in `docs/CLAIM_AUDIT.md`. `python-jose` is already gone, replaced by PyJWT 2.15.1, so its CVE-2026-85394 finding is closed on the next deploy; no library swap was done.
  - Both Dockerfiles already declare `HEALTHCHECK` (backend on `/health`, frontend on `/`) and `test_round6.py` pins them; no change needed.
  - Leftover minor findings from Overseer are not real bugs: the FK-index heuristics hit `evidence_blobs.evidence_id` (primary key), indexed `case_id` columns, and small per-case link columns only read on a single record delete; the two NotoSans font sizes are required for the Section 63 PDF. `docs/PROJECT_STATE.md` section 20 disposes them.
* Overseer first full round on `bd7efe6` (`overseer/reports/oversee-20261229-2030.md`): 3 checks PASS, 9.4/10, 0 blockers, 2 majors that were real tooling/code leftovers — the new cashout delete path appended to the unused in-process `AUDIT_LOGS` cache, and the accepted-risk entry for `seed_users()` still pointed at old line 569 (now 641). `bd61528` removes the dead cache append; the accepted-risk line is refreshed in the git-ignored `overseer/overseer.py`. Rerun on `bd61528` (`overseer/reports/oversee-20261229-2041.md`): frontend typecheck PASS, frontend lint PASS, backend pytest PASS; score 9.6/10, 0 blockers, 0 majors, 12 minors (10 FK-index heuristics, 2 NotoSans fonts — all dispositioned as above); verdict FIX FIRST by the tool's rule.
* Checks on code HEAD `bd61528`: ruff check clean and ruff format --check clean (109 files); pyright basic and strict 0 errors; vulture clean; pytest on fresh DB `qnetra_final_gate2`: 339 passed, 0 skipped; frontend `tsc --noEmit` clean, `next lint` 0 errors (2 pre-existing hook warnings), vitest 142 passed in 28 files, `next build` passed; gitleaks 0 leaks; semgrep 479 rules on 178 files, 0 findings; trivy 0 dependency vulnerabilities and 0 misconfigurations; npm audit 0; pip-audit only `pillow 13.0.0 CVE-2026-137940` (no fix listed).
* Commits after `d48ebe1`: `e1e352a`, `a2ba252`, `e85da67`, `bd7efe6`, `bd61528`, `bcfb412`, then the CI fix and this docs record. Pushed to `origin overhaul` and `main` after every check passed.
* CI follow-up `45d1e37`: the first GitHub run on `bcfb412` failed the backend job only at the backup/restore test. The GitHub runner has a newer host `pg_dump` that writes `SET transaction_timeout = 0`, and Postgres 16 rejects that setting on restore; locally the script used the container's own `pg_dump` 16, so it passed. `scripts/backup.sh` and `scripts/restore.sh` now use `docker exec` into the server container first when `POSTGRES_CONTAINER` is set explicitly; without that variable the host client preference is unchanged. The integration test passed again locally (`tests/test_wave3_integration.py`: 5 passed) and the CI rerun result is in the final report of this round.
* Open items for Pranshu: Render/Vercel deploy of this HEAD is not run; `pillow` CVE-2026-137940 needs an upgrade when a fixed release is published; live deployment state (UV-01: `HOSTING_LOCATION`, `runtime_settings.demo_login_enabled`) stays operator-owned.

## 26. Wording review verification and browser check, 2026-12-30

* Starting state: `overhaul` carried the three local wording commits from
  2026-12-29 (`a64ff0e` docs, `8ed7bd9` backend, `d74946a` frontend) ahead of
  `origin/overhaul` and `origin/main`; tree was clean.
* Full verification on a fresh database (`qnetra_verify_r5`): backend ruff
  check clean and ruff format --check clean (110 files); pyright strict 0
  errors; full pytest 342 passed, 0 skipped. Frontend `tsc --noEmit` clean,
  `next lint` 0 errors (2 pre-existing hook warnings), vitest 144 passed in 29
  files, `next build` passed. The earlier single pytest failure was local env
  only: `POSTGRES_DB` from `.env` named `qnetra_dev` while `DATABASE_URL` named
  the fresh DB, so the backup test compared two different databases; with both
  set to the fresh DB the suite passed.
* Local browser review (Playwright + Edge headless against local frontend on
  `127.0.0.1:3000` and backend on fresh DB `qnetra_ui_r5`, not the live site):
  helpdesk step 2 and review, victim receipt, officer tools on-chain panel and
  dilution calculator, case Money trail tab and the dossier preview dialog all
  loaded with zero console errors. Visible text confirmed: "claimed by victim"
  beside the claimed amount and receipt source status, dilution method
  `proportional_dilution_v1` with its reason on the calculator and the server
  result, and "Crypto tracing is live, not yet proven on a real case". Issued
  Section 63(4) dossier PDF confirmed via `pdftotext`: Annexure I claimed-by-
  victim source status, Annexure IV method and reason, Annexure V NOT VERIFIED
  lines. Screenshots are in `D:/Q-Netra-Live/ui-review/r5/` (not in git).
* Pitch deck check: regenerated PDF (6 pages) and PPTX (6 slides, exported
  through PowerPoint and rendered) show the first-hour claim (locks evidence,
  routes to 1930/NCRP, drafts the bank notice), 1930/CFCFRMS already routes a
  first-hop hold, court-stage evidence pack as lead value, no "trail in hour
  one" overclaim, and the crypto limit wording. Text checks also passed on the
  PPTX shapes/tables.
* Whole-repo wording search for the old overclaims found none left in README,
  docs, UI or pitch; no code fix was needed this round. The only change is
  this record. Commits after `bc7de1b`: `a64ff0e`, `8ed7bd9`, `d74946a`, then
  this docs commit.
* Open items for Pranshu: Render/Vercel deploy of this HEAD is not run and
  waits for his typed ok; `pillow` CVE-2026-137940 stays an accepted risk until
  a fixed release exists; live deployment settings stay operator-owned.
