# Q-Netra engineering report

Date: 2026-12-12. Branch `main`. This report describes the tree at commit
`b99af9c`, the Wave 3 checkpoint. It does not describe a deployed product.

## 1. What this report covers

This report records the audit and repair pass that took Q-Netra from a STOP
verdict with three machine blockers to a checkpoint with zero blockers. It
covers what was wrong, what was changed, how each change was proven, what is
still open, and how to rerun every check.

The product is Q-Netra: a cybercrime and fund-flow suite for Indian police and
bank fraud desks. Frontend: Next.js 14, React, Tailwind, Cytoscape. Backend:
FastAPI, Python 3.12, Postgres 16, optional Neo4j. The backend owns truth; the
browser renders.

## 2. The starting point

- The merged audit (`docs/AUDIT_MAJOR.md`) lists **31 de-duplicated blockers**.
- The first overseer run in this pass found **3 machine blockers**, all in the
  source tree: the default JWT secret, the seeded literal password, and a
  missing backup and restore path.
- The first live browser journey found **3 real failures**: the dashboard read
  returned 500, the case page clipped its right rail at 1440, and graph labels
  clipped at 360.
- One sentence: the demo looked finished while it still shipped a known signing
  key, a known password, an unchecked health route and no proof that a browser
  could complete the officer and citizen paths.

## 3. The agents

| Agent | What it does | What it may touch |
|---|---|---|
| Overseer (`overseer/overseer.py`) | Runs the real checks and one read-only check per profession. Scores are heuristics. | Reads the tree, writes `overseer/reports/` and `overseer/snapshots/`. It changes no source. |
| 13 professions (`overseer/professions/`) | Designer, Accessibility, Frontend, Backend, Database, Security, QA, Performance, Evidence, Docs, Deploy, Theme, Website. | Read-only. Each returns findings with a file and a line. |
| 9 expert audits (`docs/audit-experts/01`–`09`) | Design, security and ops, crypto forensics, foundation, accessibility, fullstack API, database and DevOps, product and legal, forensic tooling. | Docs only. |
| Senior reviewer (`docs/AUDIT_SENIOR_REVIEW.md`) | Says what it would not ship and why earlier scores were too high. | Docs only. |
| Devil's advocate (`docs/AUDIT_DEVILS_ADVOCATE.md`) | Tries to break the claims, not the code. | Docs only. |
| Wave runner (this chat's build loop, guided by `.agents/skills/*`) | Orders the work into waves, edits code and tests, runs the checks, stops on a blocker. | Source and tests, under `AGENTS.md`. It did not edit the overseer rules. |

A rule held for the whole pass: when the overseer and the code disagreed, the
code was read, and the checker was never edited to silence a finding. One
finding is reported as stale rather than silenced (see section 7).

## 4. The waves

The wave names follow the order this pass used. Each row cites the files that
exist in the tree and the tests that assert the behaviour.

### Wave 1A — secrets, boot guards and access

| Problem | Fix | How it was proven |
|---|---|---|
| A default signing key and a known seed password shipped in the tree. | `backend/app/config.py` now has no fallback key: production refuses to boot without `JWT_SECRET_KEY`; development generates a per-process secret and says so. `backend/app/db.py` takes seed passwords from `SEED_*_PASSWORD` or generates and prints them once. | `backend/tests/test_secret_config.py` (production start fails naming the variable; source has no old literal; the seed hashes the environment value). `backend/tests/test_seed_guard.py` (production seeds no demo account). `backend/tests/test_login_lockout.py`. |
| Private routes and roles were inconsistent. | `backend/app/access.py`, `backend/app/auth.py` and role checks on the routers; auditor read-only. | `backend/tests/test_case_access.py`. |

### Wave 1B — evidence, audit chain and the certificate

| Problem | Fix | How it was proven |
|---|---|---|
| The browser computed the chain, and an evidence row could change. | `backend/app/audit.py` is the single chain implementation. Migration `0004_chain_anchors_provenance` adds the anchor columns. Migration `0005_server_sha256_required` stops a null server digest. The server re-hashes stored bytes at export and refuses on a mismatch. | `backend/tests/test_ingest_provenance.py`, `backend/tests/test_commit_atomicity.py`, `backend/tests/test_sec63_route.py`, `backend/tests/test_wave3_integration.py` (download is byte-equal, chain links match). |
| The Section 63 PDF mixed browser values with server values. | `backend/app/routers/reporting.py` builds the PDF from stored rows only; unknown case is 404, missing evidence is 409. | `test_sec63_route.py` plus the new certificate test asserting no blank signature underscores. |

### Wave 1C — the server owns the case, hash and score

| Problem | Fix | How it was proven |
|---|---|---|
| Case reads and scores came from a mix of memory and made-up fields. | `backend/app/store.py`, `backend/app/routers/cases.py`, `backend/app/graph_store.py`, `backend/app/identifiers.py`, `backend/app/onchain.py`. The graph and `/api/risk` read the same stored values. | `backend/tests/test_identifiers.py`, `backend/tests/test_taint.py`, `backend/tests/test_citizen_amounts.py`, `backend/tests/test_citizen_provenance.py`. |
| Ingest replayed a file or a webhook and made a duplicate. | Content-hash de-duplication and a single write path. | `backend/tests/test_ingest_provenance.py`, `backend/tests/test_commit_atomicity.py`. |

### Wave 1D — the browser stops deciding

| Problem | Fix | How it was proven |
|---|---|---|
| The frontend recomputed hashes and taint (`frontend/lib/chain.js`, `frontend/lib/taint.js`) and had its own API fallback. | Both files were deleted. `frontend/lib/api.js` is the one client. Dashboard, tools, graph and inspector read server values. | `npm run typecheck`, `npm run lint`, `npm run build`; the Wave 3 live journey (screenshots 03, 04, 16). |

### Wave 2A — one transaction, one writer

| Problem | Fix | How it was proven |
|---|---|---|
| A case event and its audit row could be written in separate commits. | `backend/app/db.py`: `append_audit_row` takes the transaction, and a Postgres advisory lock serialises the chain. | `backend/tests/test_commit_atomicity.py`; `test_wave3_integration.py` asserts the chain after an event. |

### Wave 2B — every control bound, 360 px, language

| Problem | Fix | How it was proven |
|---|---|---|
| Labels were not tied to inputs, hidden file inputs were unreachable, and a 360 px screen stacked badly. | `frontend/components/ui/{Button,Field,Card,Table,Badge,EmptyState}.jsx`, `frontend/components/GoldenHourAnnouncement.jsx`, `lang`/`dir` follows `qnetra_lang`, the investigation area stacks below `lg`, `app/robots.js` and `app/sitemap.js`. | `npm run typecheck` (0 errors, `checkJs: true`), `npm run lint` (0), `npm run build` (0); live screenshots 12 and 13 at 360×800 measured `scrollWidth == innerWidth`. |

### BYOK — bring your own model key

| Problem | Fix | How it was proven |
|---|---|---|
| The provider key page stored or showed keys loosely, and a key could be enabled without a lawful-basis check. | `backend/app/credentials.py` (Fernet from `CREDENTIAL_ENCRYPTION_KEY`), `backend/app/routers/byok.py`, migration `0006_provider_credentials`, `frontend/app/officer/settings/api-keys/page.jsx`. Enabling disables other providers; disabling keeps the row. Save and enable both need the DPDP acknowledgement. | `backend/tests/test_byok.py` (7 tests, including a raw-key grep), live screenshots 10 and 11: masked `****8138`, Save disabled until the box is ticked. |

### Wave 3 — backup, deep health and the live proof

| Problem | Fix | How it was proven |
|---|---|---|
| No backup or restore path, a shallow `/health`, and no browser proof. | `scripts/backup.sh` (dump plus evidence archive, timestamped, outside the repo), `scripts/restore.sh` (refuses without `--yes`), `backend/fly.toml` volume and backup notes, `docs/DEPLOY.md` backup section, `backend/app/routers/health.py` (real query, evidence writable, migration head, LLM state), `reports/live/LIVE_AUDIT.md` with 16 screenshots. | `backend/tests/test_wave3_integration.py`: 5 tests, including backup then restore into a scratch database. Live journey: 13 steps PASS after 3 fixes. |
| The dashboard read returned 500 when one case had a null USDT total. | `backend/app/routers/dashboard.py` sums `value or 0`. | `backend/tests/test_router_contracts.py` and live step 2. |

## 5. The commits

| Commit | Files | Contains |
|---|---|---|
| `be2d55c` | not counted here | The agent guide, spec and architecture, and the frontend typecheck. This is the baseline the audit read. |
| `7d265fb` | **55** (+2908/−1269) | Waves 1A–1D and 2A: secrets and boot guards, evidence and chain (migrations `0004`, `0005`), server-owned case and score, the one API client, and their tests. |
| `124b2ed` | **37** (+1408/−204) | Wave 2B and BYOK: bound controls, 360 px layout, language and dir, robots and sitemap, provider credentials (`0006`), the provider page and `test_byok.py`. |
| `b99af9c` | **44** (+826/−57) | Wave 3 checkpoint: secret fixes, backup and restore, deep health, dashboard 500 fix, layout and label fixes, swallowed-exception logs, label and timeout fixes, router contract tests, live audit and 16 screenshots. |

No commit was pushed.

## 6. False positives

- The overseer said `backend/app/routers/reporting.py` "changed with no test
  change". That was true when the line was edited and false once
  `test_sec63_route.py` gained the certificate test. The run after the test was
  added has no such blocker.
- The same heuristic reports moved audit lines as changed code. A move changes
  the line number, not the behaviour; the diff shows no logic change.
- The accessibility check reads only the `<input` line. An input whose
  `aria-label` sits two lines below is reported as unlabelled. The two real
  cases (NCRP field, CSV attach input) were fixed by putting the label on the
  same line; this is a checker limit, reported, not hidden.
- "Success message runs after a caught failure" in `helpdesk` is stale: the code
  now shows `toast.warning` when every attachment failed. The checker still sees
  a `toast.success` call later in the same function.

## 7. What is still open

Every line below is a current finding, with the reason it was not fixed now.

- Designer — `frontend/components/DemoOverlay.jsx:17` — 1 hardcoded colour — cosmetic; theme work.
- Designer — `frontend/components/organs/GraphCanvas.jsx:16` — 20 hardcoded colours — cosmetic; graph palette.
- Designer — `frontend/components/organs/RiskInspectorDrawer.jsx:68` — 1 hardcoded colour — cosmetic.
- Designer — `frontend/app/officer/dashboard/page.jsx:279` — inline style block — cosmetic.
- Designer — `frontend/components/organs/GraphCanvas.jsx:335` — inline style block — cosmetic.
- Designer — `frontend/components/organs/RiskInspectorDrawer.jsx:68` — inline style block — duplicate line.
- Designer — `frontend/app/officer/tools/page.jsx` — table with no small-screen handling — a layout task, not a defect in data.
- Accessibility — `frontend/app/citizen/helpdesk/page.jsx:529` — 3 text blocks below 12px — cosmetic.
- Accessibility — `frontend/app/login/page.jsx:178` — 1 text block below 12px — cosmetic.
- Accessibility — `frontend/app/officer/settings/api-keys/page.jsx:226` — 1 text block below 12px — cosmetic.
- Accessibility — `frontend/components/DemoOverlay.jsx:13` — 2 text blocks below 12px — cosmetic.
- Accessibility — `frontend/components/Narrator.jsx:115` — 9 text blocks below 12px — cosmetic.
- Accessibility — `frontend/components/QSahayakBot.jsx:260` — 2 text blocks below 12px — cosmetic.
- Accessibility — `frontend/components/organs/GraphCanvas.jsx:329` — 1 text block below 12px — the "Fit" button.
- Accessibility — `frontend/components/ui/Badge.jsx:20` — 1 text block below 12px — shared component.
- Accessibility — `frontend/components/ui/Field.jsx:25` — 2 text blocks below 12px — shared component.
- Frontend — `frontend/app/sitemap.js:2` — commented-out code — cosmetic.
- Frontend — `frontend/components/CommandBar.jsx:63` — commented-out code — cosmetic.
- Frontend — `frontend/lib/api.js:5` — hardcoded local API host — still the development default; removing it needs a rewrite layer.
- Frontend — `frontend/tsconfig.json:12` — `strict: false` — a repo-wide migration across all JSX, a separate change.
- Frontend — `frontend/app/citizen/helpdesk/page.jsx:307` — success after caught failure — stale, see section 6.
- Backend — `backend/app/store.py:13` — case reads from process memory — a data-layer refactor across 17 routes; a design decision, not a one-line fix.
- Database — `backend/app/models.py:136` — hash column nullable — needs a migration and a scan for existing nulls; schema change was out of scope on the gate day.
- Security — `backend/app/store.py:563` — staff seeded on every boot — `seed_users()` returns early in production and takes env or generated passwords; judged acceptable.
- QA — `frontend/app` — 16 pages with no frontend test suite — no runner is configured; adding one is new scope.
- Performance — `backend/app/routers/citizen.py:440` — list builds the full queue before the 200 cap — the read is capped now, the build is not; needs a query-level page.
- Evidence — `backend/alembic/versions/0004_chain_anchors_provenance.py:21` — migration updates an evidence row — historical; `AGENTS.md` forbids editing a migration that ran.
- Docs — `docs/SPEC.md:99` — SPEC promises one report row per export; a second route writes none — wording fix.
- Website — `frontend/app/page.jsx:1` — 16 pages have no title of their own — SEO task.

## 8. How to reproduce the checks

From `D:/Q-Netra` (venv `.venv`):

```bash
./.venv/Scripts/python.exe -m ruff check backend
./.venv/Scripts/python.exe -m ruff format --check backend/app backend/tests
cd backend && POSTGRES_HOST=localhost ../.venv/Scripts/python.exe -m pytest tests -q
cd ../frontend && npm run typecheck && npm run lint && npm run build
cd .. && python overseer/overseer.py
```

Coverage is not configured: there is no `--cov` flag or coverage dependency.

Live journey (both servers must run):

```bash
# backend, from backend/
POSTGRES_HOST=localhost ../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# frontend, from frontend/
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000 npm run dev -- -H 127.0.0.1 -p 3000
```

- Backend: `http://127.0.0.1:8000`, health at `/health`.
- Frontend: `http://127.0.0.1:3000`, login at `/login`.
- Officer: `admin@cybernautics.in`, seeded password from `SEED_ADMIN_PASSWORD` (the tests use `Admin@123`).
- Citizen: `victim.demo@citizen.in`, password from `SEED_CITIZEN_PASSWORD` (tests use `Citizen@123`).
- Screens: `docs/live-audit/screens/wave3/`, report: `reports/live/LIVE_AUDIT.md`.

## 9. Before a new developer touches this repo

- The backend owns the case, the hash and the score. Do not add a browser
  digest or a fabricated fallback.
- Evidence is write-once. Migrations `0004` and `0005` enforce the anchors and
  the server digest. Never edit a migration that has run.
- The audit chain is keyed by `AUDIT_HMAC_KEY`. Without it the append refuses;
  that is deliberate.
- In development, a missing `JWT_SECRET_KEY` now means a random secret per
  process, so a restart ends every session. Set the variable to keep sessions.
- Seed accounts come from `SEED_ADMIN_EMAIL` / `SEED_*_PASSWORD`, or a generated
  password printed once. Production refuses to seed demo accounts.
- Backups go outside the repo: `BACKUP_ROOT` (default `../qnetra-backups`).
  `scripts/restore.sh` needs `--yes`.
- `reports/` is ignored by git. `reports/live/LIVE_AUDIT.md` and this report are
  tracked with `git add -f`; keep that pattern if you edit them.
- Run the checks before a commit. Do not push without Pranshu's approval.
