# AGENTS.md — Q-Netra Enterprise Suite (Cybernautics)

Rules for people and AI agents. Read `docs/PROJECT_STATE.md` before you change code.

## Project identity

- **Product:** Q-Netra (Environment 1 — Core Cybercrime & Financial Intelligence Suite)
- **Organization:** Cybernautics
- **Stack:** Next.js (App Router), React, Tailwind, Cytoscape.js, FastAPI, PostgreSQL,
  Neo4j, Docker Compose.

## Specialist subagents (`.opencode/agents/`)

1. `@ui-architect` — tactical command-center UI, dashboard, 3-pane workspace, inspector.
2. `@forensics-backend` — FastAPI ingest, RPC enrichment with offline fallback, Cypher scoring.
3. `@compliance-security` — JWT RBAC, SHA-256 audit chain, court PDF dossier.
4. `@devops-qa` — compose + healthchecks, `.env.example`, seed, build and lint checks.

## Guardrails

- **Extend, do not replace.** Inspect the folders first; keep existing routes and schemas.
- **No hardcoded demo locks.** Every graph and KPI is driven by the API, seeded data or
  live ingest.
- **Offline resilience.** An external lookup that is down returns "unavailable", never
  invented numbers presented as real.
- **Environment 1 only.** No federation or mempool-surveillance features in this UI.

## Before you change code

1. Name the one problem in one sentence. Other findings go in the summary, not the diff.
2. Search first. If a helper, route or component exists, use it.
3. Never open or commit `.env`. Never delete evidence, audit rows or a migration that ran.
   Never rewrite git history.

## While you write

4. Smallest change that solves it. No drive-by refactor, rename or reformat.
5. No unused import, export, file or dependency. No commented-out code. No TODO body in
   code that is meant to run.
6. One source of truth per thing: one fetch helper, one API client, one type, one schema.
7. Real types: no `any`, no `# type: ignore`, no `as unknown as`.
8. Handle errors where they happen. No silent `except: pass`, no empty `catch`. A failed
   user action shows a real message.
9. Every backend route: request model, response model, auth, ownership check, right status
   codes. Every frontend call: loading, error and empty state.
10. Parameterised SQL and Cypher only. No secret in client code. No new dependency without
    saying why.

## Evidence, audit and the court document

11. Hash on first write; evidence is write-once. No route, script or migration edits a blob
    or its hash.
12. Append to the audit chain. Never update or delete an audit row. Re-hash evidence on
    export and refuse on a mismatch.
13. Store UTC; the UI shows IST with the zone written next to it.
14. The Section 63(4) PDF is built on the server from stored rows only. A failed export shows
    an error, never a stand-in document.

## Before you say it is done

15. Run and paste: `ruff check`, `ruff format --check`, `pyright`, `pyright -p
    pyright-strict.json`, `vulture`, `pytest`; `tsc --noEmit`, `knip`, `next build`;
    `gitleaks`, `semgrep`.
16. Run the path you touched, or write UNVERIFIED and say what you could not run.
17. Report in numbers: files, checks passed, what is open.

## Git

18. Conventional Commits (`fix(backend): …`). One logical change per commit. The
    `commit-msg` hook enforces it (`git config core.hooksPath .githooks`).
19. Do not push, force-push or deploy unless you were asked.
