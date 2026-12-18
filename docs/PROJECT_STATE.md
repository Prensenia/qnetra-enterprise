# Q-Netra — Project State

Date: 2026-12-11. This file describes what the system does **now**, after the
critical and high fixes in `docs/FIX_PLAN.md`. Read it before you change the
audit chain, the evidence store or the Section 63 export: those three are the
parts a court case depends on.

---

## 0. Pushed

On 2026-12-11 `main` was pushed to GitHub at commit
`55b794f` (30 commits, from `40030ed`). It carries the demo fixes: the
audit-ledger check for a case view, the timeline sort, the dilution states, the
401 session end, the 404 and error screens, the helpdesk fields, the tools
caption, the Fly config and the deploy checklist. The three trial clones
(`D:/Q-Netra-Trial/frontend`, `backend`, `audit`) are fast-forwarded to the same
commit on their `trial/*` branches. Nothing is deployed.

## 1. What runs where

| part | stack | entry point |
|---|---|---|
| backend | FastAPI + SQLAlchemy + Alembic, Python 3.12 | `backend/app/main.py` |
| database | Postgres 16 (Docker compose, service `postgres`) | `docker compose up -d postgres` |
| graph | Neo4j — **optional** | `backend/app/graph_store.py`, seeded by `backend/seed_neo4j.py` |
| frontend | Next.js 14 app router, JavaScript + JSDoc types (`checkJs`, `strict`) | `frontend/app` |

The backend boots without Neo4j. `/health` reports `graph.enabled=false` and the
graph features return an empty result, not an error. Postgres is required: the
app runs migrations on boot and refuses to start if it cannot reach the DB.

Local run:

```bash
docker compose up -d postgres
cd backend && ../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

`frontend/.env.local` needs `NEXT_PUBLIC_API_URL`. Demo mode is **off** unless
`NEXT_PUBLIC_DEMO_MODE === '1'`.

---

## 2. What the server owns

After this pass the browser is a renderer. It no longer decides truth.

| fact | owner | where |
|---|---|---|
| case id | Postgres sequence `qnetra_case_seq` | `app/db.py: next_case_sequence` |
| case writes | one lock per case + one transaction | `app/store.py: locked_case` |
| audit digest | server only | `app/audit.py: digest` |
| evidence bytes | content-addressed blob on disk | `app/db.py: EVIDENCE_DIR` |
| evidence hash | re-computed from the blob at export | `app/routers/reporting.py: verified_evidence` |
| API keys | `sha256(key)` only | `app/store.py: add_api_key` |
| user identity and role | Postgres row, read per request | `app/auth.py: get_current_user` |
| client IP | the trusted proxy chain, not the raw header | `app/net.py: client_ip` |
| intake rate | 5 complaints per IP per hour, 10 uploads per case per hour | `app/ratelimit.py` |

If the frontend and the backend disagree, the backend wins and the frontend
shows the error.

---

## 3. The audit chain

Format, one line per row, exactly:

```
prev_hash|id|case_id|user_email|role|client_ip|timestamp_utc|action|details
```

* `prev_hash` is the `hash` of the previous row in `(timestamp_utc, id)` order,
  or 64 zeros for the first row.
* `timestamp_utc` is `YYYY-MM-DDTHH:MM:SSZ` — one format, sortable as text.
* `hash = sha256(line)` in hex.

A case view is a *filtered* slice of the one global chain: rows of other cases
sit between two rows of this case. So `GET /api/v1/cases/{id}/audit-trail` sends
each row with `expected_prev_hash`, the predecessor the server computed for it
from the whole ledger in `(timestamp_utc, id)` order. The browser checks the
row's digest and that link.

`app/audit.py` is the single implementation. The browser (`frontend/components/organs/AuditTrailTable.jsx`)
rebuilds the same string only to **check** the server chain. It never writes one.
A mismatch is shown as a broken chain, not repaired.

The chain is rebuilt in a defined order: `ORDER BY timestamp_utc, id`. A row
appended out of order is therefore visible.

---

## 4. Evidence and the Section 63(4) certificate

1. `POST /api/v1/citizen/cases/{case_id}/evidence` stores the bytes at
   `EVIDENCE_DIR/<sha256>`, writes an `evidence_files` row with
   `client_sha256`, `server_sha256`, `storage_path` and `size_bytes`, and audits
   `EVIDENCE_UPLOAD` with the real client IP.
2. The upload token is stored as a hash with a 24 h expiry and is rotated on
   every successful upload.
3. `POST /api/report/sec63-pdf` (`require_writer`) then:
   * checks the case exists — else 404;
   * loads the `evidence_files` rows — none means 409;
   * re-hashes each blob from disk and compares it with `server_sha256` — a
     mismatch means 409 and no document;
   * builds the PDF from those rows only (no caller-supplied hash, score or
     name is trusted);
   * inserts one immutable `reports` row with a unique `RPT-<case>-<uuid12>`;
   * audits `EXPORT_PDF` **after** the PDF exists, with `sha256=<pdf bytes>`.

The PDF streams are uncompressed, so an examiner can `grep` a digest out of the
exhibit. The frontend has no fallback: a failed export shows the server message.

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

---

## 6. Frontend states that must stay

| screen | required states |
|---|---|
| dashboard | loading, live, 401 → login, 5xx → error panel, demo only when the network fails |
| investigate | loading, ready, notFound, error |
| case submitted / my cases | live read via `GET /api/v1/citizen/cases/{id}`, empty state |
| helpdesk | name, mobile and city are required and stored on the case |
| dispatch | addressees and evidence come from the case graph and the API |

Sandbox chip: it shows only until the backend answers 2xx once; the
`qnetra:backend-live` window event clears it.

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
* `frontend/tests/` — vitest checks for session and API helpers (`npm test`).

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
restarts or redeploys. The database still keeps the evidence rows and SHA-256
digests, and the audit chain is not rewritten. A missing blob returns 409 with a
plain message that says the stored file is missing from the server disk, so the
app never serves or certifies bytes it cannot verify. For real use, mount a
persistent volume or an object store (see `docs/DEPLOY.md` section 7).

Limits that are known and accepted:

* The rate limiter is per process (see F-36).
* `TRUSTED_PROXY_CIDRS` must name the platform proxy on a real deploy; the
  default trusts only loopback, so a misconfigured proxy records the proxy IP.
* `ruff` runs `E4/E7/E9/F` only. Widening to isort/bugbear/pyupgrade touches every
  backend file, so it is a separate change.
* The Section 63(4) PDF carries the fields listed in section 4 and the BSA
  wording; legal review of the wording is still required.
