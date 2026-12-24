# AGENTS.md — Q-Netra

Rules for people and AI agents. Read this file before every turn. Read `docs/PROJECT_STATE.md` before you change the audit chain, the evidence store or the Section 63 export.

## What this project is

- Q-Netra: cybercrime and financial intelligence suite for police and bank fraud desks.
- Frontend: Next.js 15 App Router, React, Tailwind, Cytoscape.js. Files are `.js`/`.jsx` with JSDoc types; `tsconfig.json` has `checkJs: true` and `strict: true`.
- Backend: FastAPI (Python 3.12), Postgres 16, Neo4j 5.15 (optional).
- Local dev: Docker Desktop for Postgres and Neo4j, then uvicorn and `next dev`.

## Working rules

- Check before commit. Read the imports, callers and contract of a file before you edit it.
- Change only what the task needs. No drive-by refactor, rename or reformat.
- No TODO, stub, mock data or empty function unless the task asks for it. No unnecessary code and no "AI bloat".
- Use an existing dependency before you add a package. Say why for any new one.
- Strict types, no `any`. Keep JSDoc types, do not add `any`, do not weaken `tsconfig`.
- Every function gets a short comment that says why it exists, not what the syntax does.
- No secrets or machine paths in code, tests, docs or the repo. `.env` stays local and out of git.
- Run the checks after every batch and fix errors before you finish. Paste the output.
- Stop and ask before a migration, a destructive command, or a change to deploy config.
- Never touch the `demo` branch or push to `main` without approval.
- Do not push, force-push or deploy unless you were asked.
- Never open or commit `.env`. Never delete evidence, audit rows or a migration that ran. Never rewrite git history.

## Agent team

- Four roles: frontend worker (`docs/agents/frontend.md`), backend worker (`docs/agents/backend.md`), auditor (`docs/agents/auditor.md`), problem hunter (`docs/agents/problem-hunter.md`).
- A worker stays inside its own area. If a change needs the other side, it writes the needed API shape in its report and stops there.
- Each worker runs its checks before it calls the work done: frontend `npm run typecheck` and `npm run lint`, backend `pytest`.
- The auditor is read-only. It checks the change against the request, runs the checks, and reports findings with file and line.
- The problem hunter is read-only. It hunts defects, regressions, broken claims and fake results in the repo and the running app. It must prove at least one real problem per run with `file:line` or HTTP output, or report `nothing found` and get no credit. It never marks work clean and never fixes code.
- No commit and no push until the auditor has reported. The auditor report decides whether the work is done.
- The overseer (`overseer/overseer.py`) is read-only. Run it and read its report before any demo or live release.
- Freebuff reads skills from `.agents/skills/<name>/SKILL.md` and shows them as `/skill:<name>`. The files in `.opencode/agents/` are for opencode only; `docs/agents/` holds the long briefs.
- The roles are callable as `/skill:<name>` from `.agents/skills/`: overseer, go-live, designer, frontend-worker, backend-worker, auditor, security, accessibility, qa, docs, performance, website-audit.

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
npm test              # vitest
npm run build         # next build, run before a deploy
```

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
