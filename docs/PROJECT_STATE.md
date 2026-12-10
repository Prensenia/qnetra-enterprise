# Q-Netra — Project State

Date: 2026-12-10. This file describes what the system does **now**, after the
critical and high fixes in `docs/FIX_PLAN.md`. Read it before you change the
audit chain, the evidence store or the Section 63 export: those three are the
parts a court case depends on.

---

## 1. What runs where

| part | stack | entry point |
|---|---|---|
| backend | FastAPI + SQLAlchemy + Alembic, Python 3.12 | `backend/app/main.py` |
| database | Postgres 16 (Docker compose, service `postgres`) | `docker compose up -d postgres` |
| graph | Neo4j — **optional** | `backend/app/neo4j_client.py` |
| frontend | Next.js 14 app router, JavaScript + `checkJs` | `frontend/app` |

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

`app/audit.py` is the single implementation. The browser (`frontend/lib/chain.js`)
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

Backend (from the repo root, venv at `.venv`):

```bash
./.venv/Scripts/python.exe -m ruff check backend
./.venv/Scripts/python.exe -m ruff format --check <files you changed>
./.venv/Scripts/python.exe -m pyright
./.venv/Scripts/python.exe -m vulture app tests --min-confidence 80   # from backend/
POSTGRES_HOST=localhost ./.venv/Scripts/python.exe -m pytest backend/tests -q
```

Frontend (from `frontend/`):

```bash
npx tsc --noEmit
npx knip
npx next build
```

Secrets:

```bash
gitleaks dir . --config .gitleaks.toml --redact
```

`ruff format --check` over the whole `backend/app` still reports old files this
pass did not touch. Format only files you change.

`pytest` needs a live Postgres on `localhost`; the tests skip the DB-bound cases
when it is absent, so a green run with skips does **not** prove the export path.

---

## 8. Tests

* `backend/tests/test_audit_chain.py` — digest fields, order, tamper detection.
* `backend/tests/test_sec63_route.py` — export from real evidence, 404 for an
  unknown case, 409 for no evidence, 409 when the stored blob was altered.

Both use the real app and the real database. Add a test here when you touch the
export path or the digest.

---

## 9. Still open

Medium and low rows in `docs/FIX_PLAN.md` are open by design. The ones that
matter most:

* F-18 `--forwarded-allow-ips='*'` — real IPs can be spoofed unless the platform
  proxy range is set.
* F-19 citizen intake has no rate limit.
* F-27 shared default DB password in `docker-compose.yml`; ports published on
  all interfaces for local use.
* M11 the frontend is JavaScript with `checkJs`, not TypeScript.
* L1 `next@14.2.5` advisory — upgrade before the next deploy.
* L5 no paging or saved filters in the case list.
