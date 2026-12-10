# Q-Netra — Merged Fix Plan

Merges `docs/AUDIT_BACKEND_GPT62.md` (37 findings, ids `F-xx`) and
`docs/AUDIT_FRONTEND_OPUS.md` (34 findings, ids `Cx`/`Hx`/`Mx`/`Lx`).

Original ids are kept so either report can be traced. Rows marked **merged** were
reported by both audits as one defect; the row lists every source id.

Order: critical, then high, then medium, then low. Within a severity, backend,
evidence and deploy items come before UI items, because they carry the legal risk.

| id | area | what is wrong | sev | from | fix (one line) | status |
|---|---|---|---|---|---|---|---|
| F-01 | backend | Citizen case id is `100 + len(CASES)` — concurrent filings collide and the upsert overwrites another victim's case | critical | GPT62 | Mint the id from a Postgres sequence inside the insert; 409 on conflict | fixed |
| F-02 | backend | Case state is a whole-JSON read-modify-write with no lock, so concurrent writes lose rows | critical | GPT62 | Serialise the read-modify-write with a case lock and write one transaction | fixed |
| F-03 + H10 | evidence | Audit digest ignores id, timestamp, role and IP; the UI re-seals the chain in the browser | critical | GPT62 + OPUS | Hash every stored field, serve the server chain, verify it instead of re-sealing | fixed |
| F-04 + C1 | evidence + frontend | Sec 63(4) dossier is built from caller-supplied hashes and scores, and the UI prints a fake HTML certificate on failure | critical | GPT62 + OPUS | Build the PDF from real evidence rows, refuse a hash mismatch, error the UI on failure | fixed |
| C2 | frontend | Any API error (401/403/500/timeout) renders the seeded demo queue as the live caseload | critical | OPUS | Show demo data only for a true network failure; 401 → login, 5xx → error panel | fixed |
| C3 + F-16 | backend + frontend | Risk panel and VASP enrichment invent KYC, FIU RE-ID and nodal officer; unknown VASP defaults to CoinDCX | critical | OPUS + GPT62 | Return "not returned by the engine" in the UI; make `find_vasp` return `None` | fixed |
| C4 | frontend | Dispatch screen hardcodes HDFC/ICICI/Paytm/CoinDCX and one evidence file for every case | critical | OPUS | Build addressees and evidence from the case graph; refuse when unresolved | fixed |
| F-05 | deploy | `.env.example` ships `APP_ENV=production` with the demo JWT secret and an invalid `[TEMPLATE]` line | high | GPT62 | Remove `[TEMPLATE]`, leave the secret empty, default to development | fixed |
| F-06 | backend | `USERS` is cached at import, so a deleted or demoted account keeps its access | high | GPT62 | Read the user row from Postgres on every request | fixed |
| F-07 | backend | API keys are stored and returned in plaintext, unindexed and never expire | high | GPT62 | Store `sha256(key)` only, unique-index it, show the key once | fixed |
| F-08 | backend | The evidence upload token never expires and is never rotated | high | GPT62 | Store its hash with a short expiry and rotate it on use | fixed |
| F-09 | backend | Read-only auditor can generate and export court PDFs | high | GPT62 | Require `require_writer` on both PDF routes | fixed |
| F-10 | evidence | `report_id = RPT-<case_id>` + merge overwrites the record of every earlier export | high | GPT62 | One immutable row per export with a unique id | fixed |
| F-11 + F-12 | evidence | Export is audited before it happens and without the hash; a second unchained audit table fakes `client_ip` | high | GPT62 | One chained table, real IP, audit after the artefact exists | fixed |
| F-13 | evidence | Timestamps are strings in three formats and are text-sorted | high | GPT62 | One UTC format everywhere, ordered by `(timestamp_utc, id)` | fixed |
| F-14 | backend | `/api/hops`, `/api/risk`, `/api/dilution` accept a citizen token and leak case ids | high | GPT62 | Require staff | fixed |
| F-15 | evidence | Uploaded evidence bytes are discarded; only hashes are kept | high | GPT62 | Persist the blob by digest and re-hash it on export | fixed |
| F-17 | testing | No tests exist; `pytest` is installed but unused | high | GPT62 | Add tests for the Sec 63 route and the audit digest | fixed |
| H1 | frontend | "SANDBOX DATASET" chip is permanently on, in production too | high | OPUS | Derive it from the last successful backend call | fixed |
| H2 | frontend | Graph double-click fetches `/api/hops` from the page origin with no token; the error is swallowed | high | OPUS | Call the shared `fetchWalletHops` and report failure | fixed |
| H3 | frontend | Live node types are uppercase, the colour map is TitleCase, so live graphs render grey | high | OPUS | Normalise type casing at the API boundary | fixed |
| H4 | frontend | Co-pilot prints one fixed paragraph for every case as the assistant's reading | high | OPUS | Generate the summary from the loaded nodes and edges | fixed |
| H5 | frontend | Live receipt page reads only on-device demo records, so a live complaint shows no data | high | OPUS | Add `GET /citizen/cases/{id}` and read the live case | fixed |
| H6 | frontend | Every real complaint is filed as "Demo Citizen", `9999999999`, `Chandigarh` | high | OPUS | Store name/mobile/city at register and require them before submit | fixed |
| H7 | frontend | A 1.2 s timeout treats a cold start as offline and mints a fake demo session | high | OPUS | Gate the demo path on an explicit flag; show "server starting" | fixed |
| H8 | frontend | The workspace has no loading, empty or not-found state | high | OPUS | Track loading/ready/notFound/error with a way back | fixed |
| H9 | frontend | "Sec 106 / Sec 503 Restoration Packet" is a toast that produces nothing | high | OPUS | Generate and download the packet, or remove the button | fixed |
| H11 | frontend | Three green dots come from one `status === 'ok'`, while graph and RPC are off | high | OPUS | Drive each pill from its own field | fixed |
| H12 | frontend | Dashboard ledger is pinned to `CYB-2026-089` under a queue of four cases | high | OPUS | Label it explicitly and bind it to the selected row | fixed |
| M1 | frontend | One 2.5 s timeout aborts valid slow requests, then substitutes demo data | medium | OPUS | 10 s default, 30 s for report/ingest, retry instead of fallback | fixed |
| M2 | frontend | "Chronological Timeline" never sorts by timestamp | medium | OPUS | Sort a copy by parsed timestamp | fixed |
| M3 | frontend | Dilution calculator has no error or pending state | medium | OPUS | Validate inputs, try/catch, show the server message | fixed |
| M4 | frontend | Every failed upload is reported as `TAMPER_DETECTED` | medium | OPUS | Map only a 400 tamper body to tamper | fixed |
| M5 | frontend | "Add sample hop" posts no amount and toasts a ₹10,000 hop | medium | OPUS | Send a real hop body and show the returned status | fixed |
| M6 | frontend | A permanent `requestAnimationFrame` loop restyles every edge each frame | medium | OPUS | Stop the loop when the reveal ends | fixed |
| M7 | frontend | Legend contradicts the drawing | medium | OPUS | Render the legend from `NODE_COLOR` | fixed |
| M8 | frontend | Graph is mouse-only; no keyboard or text alternative | medium | OPUS | Add a node list that drives the same selection | fixed |
| M9 | frontend | Body copy is 9–11 px on the officer side | medium | OPUS | 12 px minimum | fixed |
| M10 | frontend | Sign-in ships the seeded victim password pre-filled plus a revenue simulator | medium | OPUS | Empty fields, separate demo disclosure | fixed |
| M11 | frontend | No TypeScript and no response shape checks | medium | OPUS | Deferred — see "still open" | WON'T FIX — the frontend is JavaScript with `checkJs`; converting ~60 files is a rewrite, not a fix |
| M12 | frontend | Missing empty and error states on My Cases and the VASP directory | medium | OPUS | Add explicit empty/error states | fixed |
| F-18 | backend | `--forwarded-allow-ips='*'` lets a client spoof its IP and bypass the login throttle | medium | GPT62 | Trust only the platform proxy CIDRs | fixed |
| F-19 | backend | Public case intake has no auth, rate limit or body cap; citizen rows are labelled "confirmed" | medium | GPT62 | Cap size and count, label rows unverified | fixed |
| F-20 | backend | Webhook appends unbounded nodes and edges | medium | GPT62 | Cap nodes/edges per case | fixed |
| F-21 | backend | Unbounded base64 decode into Pillow | medium | GPT62 | Cap image size and `MAX_IMAGE_PIXELS` | fixed |
| F-22 | backend | `case_id` is written into `Content-Disposition` unescaped | medium | GPT62 | Restrict the filename to `[A-Za-z0-9._-]` | fixed |
| F-23 | backend | Client `history` is spliced into the LLM messages, so a caller can inject a `system` role | medium | GPT62 | Accept only user/assistant roles, cap length | fixed |
| F-24 | backend | Ingest defaults `case_id` to a seeded case | medium | GPT62 | Make `case_id` required | fixed |
| F-25 | backend | No foreign keys; no index or unique constraint on `api_keys.key` | medium | GPT62 | Add the constraint in a new migration | fixed |
| F-26 | backend | Migrations and seeding run at module import | medium | GPT62 | Move to the lifespan handler | fixed |
| F-27 | backend | Shared DB/Neo4j passwords as defaults; data ports published on all interfaces | medium | GPT62 | Require secrets in production; bind to 127.0.0.1 | fixed |
| F-28 | backend | `/health` returns the raw driver exception | medium | GPT62 | Log it, return a fixed message | fixed |
| L1 | frontend | `next@14.2.5` advisory; caret ranges | low | OPUS | Upgrade when the deploy is next touched | fixed |
| L2 | frontend | No `not-found.jsx`, no error boundary | low | OPUS | Add `app/not-found.jsx` and `app/error.jsx` | fixed |
| L3 | frontend | Icon-only nav rail; "Investigation Graph" always opens the jury case | low | OPUS | Write `qnetra_active_case` and label the rail | fixed |
| L4 | frontend | Dead code: `runDilution`, `apiUpload`, `verifyHash` | low | OPUS | Remove the unused paths | fixed |
| L5 | frontend | No paging, no saved filter, search only on id and title | low | OPUS | Out of scope for this pass | WON'T FIX — product decision for this pass; the audit endpoints now take a `limit` |
| L6 | frontend | Expired token is never detected | low | OPUS | Redirect to login on 401 | fixed |
| F-29 | backend | `/onchain/enrich` has no auth and returns simulated data as if real | low | GPT62 | Require staff, mark the source unavailable | fixed |
| F-30 | backend | Dead `require_role`/`require_admin`; admin role list copied three times | low | GPT62 | One role constant, one guard | fixed |
| F-31 | backend | Mutable Pydantic defaults | low | GPT62 | `Field(default_factory=...)` | fixed |
| F-32 | backend | Full scans per request for correlations and triage stats | low | GPT62 | Index in memory | OPEN — the correlation scan is O(cases); a node index must stay in step with the JSON store on every save, so it needs its own change and a benchmark |
| F-33 | backend | Audit endpoints are unpaginated | low | GPT62 | Cap the page size | fixed |
| F-34 | backend | A citizen cannot open their own case graph | low | GPT62 | Allow the case owner | fixed |
| F-35 | backend | `one_or_none()` on `api_keys` can raise 500 | low | GPT62 | Unique index + `.first()` | fixed |
| F-36 | backend | Login throttle is per process | low | GPT62 | Move to a table | OPEN — a shared throttle needs a table and a migration; `fly.toml` keeps one machine, so the in-process window is correct today |
| F-37 | backend | No input length caps on identity fields | low | GPT62 | Add `max_length` | fixed |

## Scope agreed for this pass

- Pass 1 fixed every **critical** and **high** row: 7 critical rows and 22 high
  rows, which cover 33 findings.
- Pass 2 fixed every **medium** and **low** row that a code change can solve:
  22 medium rows and 12 low rows. Two rows are open and two are won't-fix; each
  reason is written on the row above.
- Add the two missing tests (Sec 63 route, audit digest) and run the full check set.
- Medium and low rows stay open unless a fix is a one-line change in a file that is
  already being edited for a critical or high row.
