# AGENTS.md — Q-Netra

Rules for people and AI agents. Read this file before every turn. Read `docs/PROJECT_STATE.md` before you change the audit chain, the evidence store or the Section 63 export.

## What this project is

- Q-Netra: cybercrime and financial intelligence suite for police and bank fraud desks.
- Frontend: Next.js 14 App Router, React, Tailwind, Cytoscape.js. Files are `.js`/`.jsx`; `tsconfig.json` has `checkJs: false`.
- Backend: FastAPI (Python 3.12), Postgres 16, Neo4j 5.15 (optional).
- Local dev: Docker Desktop for Postgres and Neo4j, then uvicorn and `next dev`.

## Working rules

- Check before commit. Read the code and the docs first; do not guess.
- No unnecessary code and no "AI bloat". Smallest change that solves the named problem.
- Strict types, no `any`. The frontend is JavaScript today: keep JSDoc types, do not add `any`, do not weaken `tsconfig`.
- Every function gets a short comment that says why it exists, not what the syntax does.
- No secrets or keys in code, tests, docs or the repo. `.env` stays local and out of git.
- No scope creep. Only the asked change. Other findings go in the reply, not in the diff.
- Run typecheck, lint and tests before you say the work is done, and paste the output.
- Never touch the `demo` branch or push to `main` without approval.
- Do not push, force-push or deploy unless you were asked.
- Never open or commit `.env`. Never delete evidence, audit rows or a migration that ran. Never rewrite git history.

## Where things live

- `docs/SPEC.md` — what the product does: screens, API routes, data.
- `docs/ARCHITECTURE.md` — how a request flows, auth, evidence handling.
- Source of truth for design: `docs/SPEC.md` and `docs/ARCHITECTURE.md`. If code and docs disagree, fix the docs in the same change.
- `docs/AUDIT_BACKEND_GPT62.md` — backend audit, ids `F-xx`.
- `docs/AUDIT_DEVILS_ADVOCATE.md` — adversarial review.
- `docs/AUDIT_FRONTEND_OPUS.md` — frontend audit, ids `Cx`/`Hx`/`Mx`/`Lx`.
- `docs/FIX_PLAN.md` — merged finding list with status.
- `docs/PROJECT_STATE.md` — what is done on date, known limits, open rows.
- `docs/DEPLOY.md` — Fly.io (API, Mumbai) and Vercel (frontend) checklist.
- `docs/AUDIT_2026-12-10.md` — audit pass of 2026-12-10.
- `backend/app/main.py` — app, lifespan, routers. `backend/app/store.py` — cases, audit chain. `backend/app/routers/` — HTTP routes.
- `frontend/app/` — routes. `frontend/components/` — shells and organs. `frontend/lib/api.js` — the one API client. `frontend/lib/session.js` — per-tab session.

## Key rules for this product

- The backend owns truth. The browser renders, it does not decide a case id, a hash or a score.
- Hash evidence on first write. Evidence is write-once; re-hash it at export and refuse on a mismatch.
- Append to the audit chain. Never update or delete an audit row.
- Store UTC; the UI shows IST with the zone written next to it.
- The Section 63(4) PDF is built on the server from stored rows only. A failed export shows an error, never a stand-in document.
- Environment 1 only. No federation or mempool-surveillance features in this UI.
- Every officer output carries: "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023."

## How to run checks

Frontend (from `frontend/`):

```bash
npm run typecheck     # tsc --noEmit
npm run lint          # next lint
npm run build         # next build, run before a deploy
```

There is no frontend test runner configured, so there is no `npm run test`.

Backend (from the repo root; the venv is `.venv`):

```bash
./.venv/Scripts/python.exe -m ruff check backend
./.venv/Scripts/python.exe -m ruff format --check backend/app backend/tests
cd backend && ../.venv/Scripts/python.exe -m pyright
cd backend && ../.venv/Scripts/python.exe -m pyright -p pyright-strict.json
cd backend && POSTGRES_HOST=localhost ../.venv/Scripts/python.exe -m pytest tests -q
```

`pytest` needs Postgres on `localhost`. Without it the DB tests skip, so a green run with skips does not prove the export path.

## Before you say it is done

1. Run the checks for the part you touched. Paste the output.
2. Run the path you touched, or write UNVERIFIED and say what you could not run.
3. Report in numbers: files changed, checks passed, what is still open.
4. Conventional Commits (`fix(backend): …`). One logical change per commit.
