# Q-Netra — Frontend & Product Audit

Date: 2026-12-10
Scope: Next.js 14 App Router frontend (`frontend/`), its calls into the FastAPI backend (`backend/`), and the product a cybercrime investigator actually gets.
Method: read-only source review of the working tree at `D:\Q-Netra` (commit `40030ed` + uncommitted changes). Docker, the backend, and the dev server were **not** started. No file was modified. Findings that need a running app carry **UNVERIFIED**.

This audit is independent. `docs/AUDIT_2026-12-10.md` was not read.

---

## Findings, by severity

| # | Sev | Finding | Where |
|---|-----|---------|-------|
| C1 | Critical | Sec 63(4) dossier export never reaches the server: the request has no `Authorization` header, so the 401 is caught and a browser-made HTML "certificate" is shown instead — silently, as success | `frontend/lib/api.js:460-475` |
| C2 | Critical | Any API failure (401, 403, 500, timeout) renders the seeded demo queue as if it were the live caseload | `frontend/app/officer/dashboard/page.jsx:54-77` |
| C3 | Critical | Risk Inspector invents KYC status, FIU RE-ID and nodal officer when the backend does not return them, and prints them in the panel the dossier cites | `frontend/components/organs/RiskInspectorDrawer.jsx:53-57` |
| C4 | Critical | Dispatch screen hardcodes HDFC / ICICI / Paytm / CoinDCX and one HDFC evidence filename for every case, including SBI–WazirX cases | `frontend/app/officer/cases/[caseId]/dispatch/page.jsx:74-80` |
| H1 | High | "SANDBOX DATASET" badge is always on: `isDemoMode` starts `true` and nothing ever clears it, in production too | `frontend/context/DemoModeContext.jsx:7`, `frontend/components/DemoOverlay.jsx:8` |
| H2 | High | Graph node expansion on double-click fetches `/api/hops/<id>` from the frontend origin with no token; it 404s and the error is swallowed, so the control is dead | `frontend/components/organs/GraphCanvas.jsx:141-152` |
| H3 | High | Real `/api/hops` nodes use uppercase types (`VICTIM`, `BANK`, `WALLET`) but the graph colours key on TitleCase, so live graphs render every node grey | `frontend/components/organs/GraphCanvas.jsx:11-17`, `backend/app/graph_store.py:1-20` |
| H4 | High | Assistive co-pilot shows one fixed paragraph ("Funds traced … into an FIU-IND reporting VASP nodal account") for every case, labelled as the assistant's reading of the graph | `frontend/components/organs/AssistiveCoPilot.jsx:10` |
| H5 | High | Citizen receipt page reads only on-device demo records; a complaint filed against the live backend opens a receipt with no case data and no bank freeze desk | `frontend/app/citizen/case-submitted/[caseId]/page.jsx:15-43` |
| H6 | High | Every real login is filed as "Demo Citizen", mobile `9999999999`, city `Chandigarh`, because a real sign-in stores no `qnetra_user` | `frontend/app/citizen/helpdesk/page.jsx:204`, `frontend/app/login/page.jsx:88-95` |
| H7 | High | A slow-but-alive backend (cold start) is treated as "unreachable" after 1.2 s; the login then mints a fake demo session that makes every later call 401 | `frontend/app/login/page.jsx:68-97` |
| H8 | High | Investigation workspace has no loading, empty or not-found state: an unknown case shows an empty canvas and "Select a node to inspect" with no way out | `frontend/app/officer/investigate/[caseId]/page.jsx:75-79, 240-260` |
| H9 | High | "Generate BNSS Sec 106 / Sec 503 Fund Restoration Packet" is a success toast that produces nothing, on two screens | `frontend/app/citizen/my-cases/page.jsx:57`, `frontend/app/officer/cases/[caseId]/dispatch/page.jsx:88` |
| H10 | High | The "chain verified" badge is computed over a sessionStorage copy that the app re-seals whenever the server returns more entries, so tamper evidence can be reset by a reload | `frontend/lib/api.js:472-492`, `frontend/components/organs/AuditTrailTable.jsx:30-40` |
| H11 | High | Command bar shows PostgreSQL, Neo4j and RPC all green from one `status === 'ok'` field, while `/health` reports `graph.enabled: false` and `rpc_adapter: fallback_simulator` | `frontend/components/CommandBar.jsx:57-90`, `backend/app/routers/health.py:11-25` |
| H12 | High | Dashboard ledger is pinned to `CYB-2026-089` under the queue, so the custody view does not follow the case the investigator is looking at | `frontend/app/officer/dashboard/page.jsx:235` |
| M1 | Medium | One global 2.5 s timeout aborts valid slow requests, and the catch then substitutes demo data instead of reporting a slow server | `frontend/lib/api.js:19-42` |
| M2 | Medium | "Chronological Timeline" never sorts by timestamp; out-of-order hops show `[+0 sec]` and a wrong elapsed time | `frontend/components/organs/TimelineOrgan.jsx:11-33` |
| M3 | Medium | Dilution calculator has no error or pending state; a rejected request is an unhandled promise rejection and the button looks dead | `frontend/components/organs/DilutionCalculator.jsx:15-18` |
| M4 | Medium | Any non-2xx evidence upload is reported as `TAMPER_DETECTED` (a legal claim), including 403, 413 and timeouts | `frontend/hooks/useFileIngest.js:132-141` |
| M5 | Medium | "Add sample hop (₹10,000)" posts a body with no amount and no source/target, then toasts that a ₹10,000 hop was added; offline it toasts success and changes nothing | `frontend/app/officer/dashboard/page.jsx:80-95` |
| M6 | Medium | The graph runs a permanent `requestAnimationFrame` loop that restyles every edge each frame; it never stops until unmount | `frontend/components/organs/GraphCanvas.jsx:190-225` |
| M7 | Medium | Legend contradicts the drawing: "Victim / Bank" is one emerald swatch but Bank is blue, and "Bridge / Mixer" is orange while Mixer is red | `frontend/components/organs/GraphCanvas.jsx:11-17, 245-258` |
| M8 | Medium | Graph nodes exist only inside a canvas: no tab focus, no keyboard selection, no text alternative; the inspector is unreachable without a mouse | `frontend/components/organs/GraphCanvas.jsx:141` |
| M9 | Medium | Body copy is 9–11 px in the inspector, ledger, timeline, table headers and legends, below a comfortable laptop reading size | e.g. `RiskInspectorDrawer.jsx:41-45`, `AuditTrailTable.jsx:58-70` |
| M10 | Medium | Login ships with the seeded citizen password pre-filled and a "VBYLD 2027 Policy & Revenue Brief" revenue simulator on the sign-in screen of a police product | `frontend/app/login/page.jsx:47-48, 195-225` |
| M11 | Medium | No TypeScript and no runtime shape checks anywhere; API responses are used as if the contract is guaranteed, so a field rename becomes a blank screen | whole `frontend/` (all `.jsx`/`.js`) |
| M12 | Medium | Missing empty/error states: My Cases renders only a heading when the list is empty; VASP directory silently swaps in a fallback list; the ledger's zero-entry state is a single grey word | `frontend/app/citizen/my-cases/page.jsx:32-38`, `frontend/app/officer/vasp-directory/page.jsx:19-24` |
| L1 | Low | `next@14.2.5` carries the PostCSS advisory, and every dependency uses a `^` range with a lockfile that is not verified in CI | `frontend/package.json:14-28` |
| L2 | Low | No `not-found.jsx` and no error boundary: a bad case id or a render throw drops the officer out of the shell | `frontend/app/` |
| L3 | Low | Nav rail is 64 px of unlabelled icons; "Investigation Graph" always points at `CP-CYBER-2026-001` because nothing writes `qnetra_active_case` | `frontend/components/NavRail.jsx:9-29` |
| L4 | Low | Dead code paths: `runDilution` in the workspace is never called, `apiUpload` and `verifyHash` have no caller | `investigate/[caseId]/page.jsx:94-97`, `lib/api.js:575-586`, `hooks/useFileIngest.js:128` |
| L5 | Low | No pagination, no saved filter, no column sort except ₹ exposure; search matches only case id and title, not wallet, UTR or victim | `frontend/app/officer/dashboard/page.jsx:173-225` |
| L6 | Low | Expired or revoked JWT is never detected: no 401 interceptor, no session-expiry message, the user stays on a screen that quietly shows fallback data | `frontend/lib/api.js:19-42`, `frontend/components/RootShell.jsx:12-22` |

Count: **4 critical, 12 high, 12 medium, 6 low** (34 findings).

---

## Findings in detail

### C1 — Court dossier silently bypasses the server
`frontend/lib/api.js:460-475`

```js
const res = await fetch(`${API}/api/report/sec63-pdf`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },   // no Authorization
```

The backend route requires staff (`backend/app/routers/reporting.py:46`, `require_staff`). Without a token it returns 401, `res.ok` is false, the code throws `dossier service unavailable`, and the catch builds `buildCourtDossierHtml()` instead. On a **fully working** deployment the officer therefore always gets the on-device HTML certificate, never the server PDF, and never the `GeneratedReport` ledger row that the server writes. The HTML version asserts facts it cannot know ("hosted in AWS ap-south-1 (Mumbai)", "re-computed at export and compared against the chain-of-custody ledger", a "Report Verification ID") and prints blank DSC lines.

Why it matters: this is the artefact an IO hands to court. It claims a verification that did not run, and the export leaves no server-side record that it happened.

Fix: send `Authorization: Bearer <token>` (reuse `api()` with a blob response option). Only fall back to the local certificate when `isBackendUnreachable` is true, and stamp the fallback "UNSIGNED DRAFT — not a Sec 63 certificate".

### C2 — API errors are shown as the live caseload
`frontend/app/officer/dashboard/page.jsx:54-77`

```js
} catch {
  const local = listDemoCases()
  ...
  setSummary({ ...DEMO_SUMMARY, bridge_queue: ... })
  setOffline(true)
```

The catch has no error argument. A 401 (expired token), a 403, a 500, a 404 or a 2.5 s timeout all produce three seeded cases with plausible ₹ values and SLA clocks. The only signal is one amber strip further down the page, and at 2.5 s the user may already be reading the numbers.

Why it matters: an investigator can open "CYB-2026-089", dispatch a notice, and export a dossier against a case that does not exist on the server.

Fix: branch on `isBackendUnreachable(err)`. Show the demo queue **only** for a true network failure, clearly framed as a preview with a "Retry" button. For 401 → sign-in redirect; for 5xx → an error panel with the request id.

### C3 — Risk Inspector fabricates compliance fields
`frontend/components/organs/RiskInspectorDrawer.jsx:53-57`

```js
KYC Status: {risk.kyc || 'PAN + Aadhaar Verified'} • FIU-IND RE-ID: {risk.re_id || (isBankNode ? 'N/A (bank)' : 'VA000412')}
...
Nodal Officer: {risk.nodal_officer || 'lea-compliance@coindcx.com'} • Freeze SLA: {risk.freeze_sla || '< 4 hrs'}
```

`backend/app/routers/forensics.py:110-117` and `graph_store.risk()` return none of `kyc`, `re_id`, `nodal_officer`, `freeze_sla`, `network`, `token`. Every one of those lines is therefore a default, printed as fact. The dossier's `dossierRisk()` reads from this same panel.

Why it matters: a claim that a suspect account is "PAN + Aadhaar Verified" with a live FIU RE-ID is the kind of sentence that destroys a witness box. It is invented.

Fix: render "not returned by the engine" for absent fields, or drop the row. Never substitute a positive compliance assertion.

### C4 — Dispatch screen is the same notice for every case
`frontend/app/officer/cases/[caseId]/dispatch/page.jsx:74-80, 24-40`

The panel hardcodes "HDFC Bank — 1800-1600 / 1800-2600", "ICICI / Paytm Mule Nodal Desk", "CoinDCX FIU-IND Compliance Desk" and the evidence line `HDFC_Statement_Nov2026_UTR432918475612.csv — SHA-256: 9f2c4b1e…`. `offlineNotice()` and the POST body name the same three institutions. The case id in the URL only changes the header.

Why it matters: open `CYB-2026-089` (SBI → WazirX, ₹1.42 Cr) and the screen tells the officer the freeze is going to HDFC and CoinDCX. A wrong addressee on a §94/§168 notice is a lost lien and a wasted golden hour.

Fix: build the institution list, evidence file and SHA from `caseData`/the case API. Refuse to render a notice with no institution resolved, and say which node is unresolved.

### H1 — "SANDBOX DATASET" is permanent
`frontend/context/DemoModeContext.jsx:7`, consumed at `frontend/components/DemoOverlay.jsx:8`

`useState(true)`, and `setIsDemoMode` has no caller anywhere in the tree. Every build — including a real one against the live API — carries a fixed "SANDBOX DATASET" chip and an amber "SANDBOX · PILOT DATASET" chip in the command bar.

Why it matters: the label is either wrong (live data marked as fake) or trained away by the user. Both are bad in a product whose whole claim is evidentiary honesty.

Fix: derive it from the last successful backend call, set it false on a 2xx, and keep it true only for `isBackendUnreachable`.

### H2 — Dead graph-expansion control
`frontend/components/organs/GraphCanvas.jsx:141-152`

```js
const res = await fetch(`/api/hops/${id}`)
...
} catch {}
```

No `NEXT_PUBLIC_API_URL`, no `Authorization`, and the catch is empty. In dev this hits `localhost:3000/api/hops/...` → 404 HTML → `res.json()` throws → swallowed.

Why it matters: the only way to grow a trail past the loaded hops looks broken, and the officer gets no message.

Fix: call the shared `fetchWalletHops(id)` (it already handles the base URL, the token and the offline fallback) and toast on failure.

### H3 — Live graphs render grey
`frontend/components/organs/GraphCanvas.jsx:11-17, 103`

`NODE_COLOR` keys are `Victim, Bank, Exchange, Mixer, Bridge`. `backend/app/graph_store.py` emits `VICTIM, BANK, EXCHANGE, WALLET, BRIDGE, MIXER`, and `citizen.py` emits `BankAccount, UPI, VASPExchange, CryptoWallet`. Everything not in the map falls to `#6b6579`.

Why it matters: the taint colouring still works, but the entity type — the first thing an investigator reads off a graph — disappears on real data while the legend still promises colours.

Fix: normalise type casing at the API boundary (or add a case-insensitive lookup plus aliases) and fail the build if a type has no colour.

### H4 — Fabricated "AI" case summary
`frontend/components/organs/AssistiveCoPilot.jsx:10`

`summaryEn` is a constant string describing mule UPIs, an FIU-IND nodal account and offshore wallets, rendered under the heading "translates graph findings into plain English/Hindi". It is identical for a five-node HDFC–CoinDCX case and a Tornado mixer case.

Why it matters: it reads as an analytical conclusion, inside the case workspace, and it will be quoted into a notice.

Fix: generate it from the loaded nodes/edges, or label it "template wording — edit before use" and pre-fill the notice box rather than the findings panel.

### H5 — Live receipt is blank
`frontend/app/citizen/case-submitted/[caseId]/page.jsx:15-43`

The page only looks in `listDemoCases()`. When `createCitizenCase` succeeds against the backend (`demo: false`), `record` is `null`, so `ts` falls back to "now", the hashed material is empty, and `lookupBank(undefined)` returns nothing — the freeze-desk card that the screen exists for disappears.

Why it matters: the victim's acknowledgement, the SHA-256 on it, and the bank fraud number are the three things the helpdesk promises. On the live path all three are wrong or missing.

Fix: `GET /api/v1/citizen/cases/{id}` (or read from the create response), then hash the returned case, not `now`.

### H6 — Real victims are filed as "Demo Citizen"
`frontend/app/citizen/helpdesk/page.jsx:204`

```js
complainant_name: stored?.name || 'Demo Citizen',
mobile: '9999999999',
city: 'Chandigarh',
```

`qnetra_user` is only written by the demo sign-in path (`app/login/page.jsx:26`). A real registration stores `qnetra_role` and `qnetra_user_email` only, so `stored` is null.

Why it matters: the FIR-adjacent record carries a false complainant name, a false mobile and a false city — on a form that is the citizen's statement.

Fix: store `name`/`mobile`/`city` on real login and registration, make them required fields in step 1, and refuse submit without them.

### H7 — Slow backend becomes a fake session
`frontend/app/login/page.jsx:68-97`

`/api/auth/login` is attempted with `timeoutMs: 1200`. A Fly.io cold start exceeds that → `AbortError` → `isBackendUnreachable` is true → the next call in `catch` signs in with `DEMO_TOKEN` if the email/password match a seeded account. From then on every request carries a token the server rejects, and dashboards fall into C2.

Why it matters: the failure looks like "the system is empty", not "the server is starting". On a live deployment the fallback is a silent lie.

Fix: gate the demo path on `process.env.NEXT_PUBLIC_DEMO_MODE === '1'`, and show "Server is starting (retrying…)" with a manual retry instead of a synthetic session.

### H8 — Workspace dead end
`frontend/app/officer/investigate/[caseId]/page.jsx:75-79`

On load: `fetchWalletHops(caseId)` → for a case id `get_hops()` returns `{nodes: [], edges: []}` → falls through to `/api/v1/cases/{id}/graph`; if that 404s the promise rejects, `toast.error('Hops load failed')` fires and `nodes` stays `[]`. There is no case-not-found panel, no retry, no loading skeleton, and the canvas area is empty with a small "Select a node to inspect" in the right rail.

Why it matters: a typo'd or deleted case id, or a token problem, produces a screen that looks like a working, empty investigation.

Fix: track `loading | ready | notFound | error`, show a named state with a "Back to case queue" link, and stop calling the wallet endpoint with a case id.

### H9 — Legal packet button does nothing
`frontend/app/citizen/my-cases/page.jsx:57` and `frontend/app/officer/cases/[caseId]/dispatch/page.jsx:88`

```js
onClick={() => toast.success('BNSS Sec 106 / Sec 503 Fund Restoration Packet generated')}
```

No request, no file, no tracked artefact.

Why it matters: a success message for a legal document that does not exist teaches the user the system is producing filings it is not. If it is audited later, there is nothing.

Fix: generate the packet (the text already exists in `AssistiveCoPilot`) and download it, or remove the button.

### H10 — The "verified chain" proves the wrong thing
`frontend/lib/api.js:472-492`

`sealLedger` returns the stored sessionStorage chain only while `stored.length >= rawEntries.length`; the moment the server has one more entry, all entries are re-hashed and rewritten. `AuditTrailTable` then shows "[✓] CHAIN RECOMPUTED — n entries" from that copy.

Why it matters: the chain is computed in the same browser that stores it, and a partial re-seal erases the exact tamper evidence the UI advertises. A court will ask who generated the hashes and where they are held.

Fix: treat the server's `prev_hash/hash` as authoritative (the backend `store.py` builds one), verify against a server-supplied chain, and label the browser copy "this tab only".

### H11 — Three green dots from one boolean
`frontend/components/CommandBar.jsx:57-90`

`const healthy = health?.status === 'ok'`, then three `<span class="bg-healthy animate-pulse">` pills labelled PostgreSQL, Neo4j, RPC. `/health` returns `graph: {enabled: false}` and `rpc_adapter: "fallback_simulator"` — and Nodeo4j is off by design.

Why it matters: the status strip is read as "the evidence pipeline is live". Two of the three are known-off.

Fix: drive each pill from its own field and render "optional/off" in grey, not "healthy" in green.

### H12 — Ledger does not follow the selected case
`frontend/app/officer/dashboard/page.jsx:235`

`<AuditTrailTable caseId="CYB-2026-089" />` sits directly under a queue of four cases. Clicking a row does not change it.

Why it matters: it invites the reader to assume the custody trail belongs to the case they are scanning.

Fix: label it explicitly ("CYB-2026-089 custody ledger") or bind it to a selected row.

### M1 — 2.5 s timeout with a data substitution on failure
`frontend/lib/api.js:19-42` — every call is aborted at 2.5 s, and callers treat the abort as "backend unreachable", which triggers demo data. A large graph or a PDF build can legitimately exceed 2.5 s.

Fix: 10 s default, 30 s for report/ingest, and a retry affordance instead of silent fallback.

### M2 — Unsorted "chronological" timeline
`frontend/components/organs/TimelineOrgan.jsx:11-33` — `edges.filter(...)` keeps insertion order. `secondsBetween` clamps negatives to 0, so an out-of-order file renders `[+0 sec]` and contradicts the graph.

Fix: sort a copy by parsed timestamp before rendering, and show "timestamp order unknown" when a hop has none.

### M3 — Dilution calculator can fail silently
`frontend/components/organs/DilutionCalculator.jsx:15-18` — `await calculateDilution(...)` outside try/catch. A 422 (e.g. a cleared number field → `NaN`) rejects, nothing renders, the button appears dead. Inputs also accept `NaN` from `parseFloat('')`.

Fix: validate hops, wrap in try/catch, show a pending state and the server's message.

### M4 — "TAMPER_DETECTED" for every failure
`frontend/hooks/useFileIngest.js:132-141` — any `!res.ok` sets `TAMPER_DETECTED`, including 403 (not your case), 413 (too large) and a proxy error. This string means "the evidence was altered".

Fix: map 400 with body `TAMPER_DETECTED` to tamper; everything else to its own message.

### M5 — Webhook button claims work it did not do
`frontend/app/officer/dashboard/page.jsx:80-95` — body is `{ event: 'live', case_id: 'CYB-2026-089' }`; the backend reads `source_id/target_id/amount` and defaults to `10000` between `WEBHOOK_SRC` and `WEBHOOK_TGT`. In the demo branch it toasts success and reloads unchanged data.

Fix: send a real synthetic hop, or label the button "Simulate webhook (demo)" and show the returned status.

### M6 — Permanent animation loop
`frontend/components/organs/GraphCanvas.jsx:190-225` — `requestAnimationFrame` re-schedules itself and writes `line-dash-offset` plus per-node opacity on every frame for graphs ≤120 elements. It runs for the whole session, not just the reveal.

Why it matters: fan noise and battery on the laptop an IO uses all shift; it also competes with cytoscape's own render loop on larger cases.

Fix: stop the loop when the reveal finishes, and animate the dash with a CSS/SVG style or a low-frequency `setInterval`.

### M7 — Legend vs drawing
`frontend/components/organs/GraphCanvas.jsx:11-17, 245-258` — `NODE_COLOR` has Victim emerald, Bank blue, Mixer red; the legend merges Victim/Bank into emerald and labels a red node orange.

Fix: render the legend from `NODE_COLOR`.

### M8 — Graph is mouse-only
`frontend/components/organs/GraphCanvas.jsx:141` — cytoscape draws to canvas; nodes are not in the DOM, so there is no tab stop, no `aria-label` per node, no keyboard "next node". The inspector, the dispatch link and the dossier target all depend on selecting a node.

Fix: add a text list of nodes next to the canvas (or a `<select>`) that drives the same `onNodeSelect`, and keep it in sync with clicks.

### M9 — 9–11 px body text
`RiskInspectorDrawer.jsx:41-45`, `AuditTrailTable.jsx:58-70`, `TimelineOrgan.jsx:44-52`, `GraphCanvas.jsx:112-125` — labels, rule descriptions, hop metadata and edge taint labels all sit at `text-[10px]`/`font-size: 9`.

Why it matters: on a 1366×768 issued laptop, at arm's length, this is below the readable floor; the citizen side already ships a 115 % mode, the officer side has none.

Fix: 12 px minimum for body, 14 px for values the officer must transcribe, and a density toggle.

### M10 — Demo furniture on the sign-in screen
`frontend/app/login/page.jsx:47-48, 195-225` — the email and password fields start pre-filled with `victim.demo@citizen.in` / `Citizen@123`, and a footer link opens a "VBYLD 2027 Policy & Revenue Brief" with district/VASP sliders.

Why it matters: this is the front door of a police system. A prefilled victim credential and a pitch deck read as a prototype.

Fix: empty fields, a separate "demo access" disclosure, and move the brief out of the product.

### M11 — No types, no contract guard
All UI is `.jsx` with no TypeScript, no `propTypes`, no schema validation. `RiskInspectorDrawer` reads `risk.overall_score`, `Dashboard` reads `summary.bridge_queue`, `my-cases` reads `c.scam_type` — all unguarded. One backend rename becomes a blank or `NaN` screen with no error.

Fix: introduce `tsconfig` + `.tsx` incrementally from `lib/api.js` outward, or validate responses with a small schema checker at the `api()` boundary.

### M12 — Missing empty and error states
`frontend/app/citizen/my-cases/page.jsx:32-38` renders only `<h1>My Cases</h1>` and a "Copy email" button when the list is empty — no explanation, no link back to the helpdesk. `officer/vasp-directory/page.jsx:19-24` swaps in `VASP_FALLBACK` on any error and only answers "No matching exchanges" for a search miss.

Fix: distinct "you have not filed a complaint yet → Start a complaint" and "could not reach the directory → showing bundled copy, last updated …" states.

### L1–L6 (short)
- **L1** `frontend/package.json:14-28` — `next@14.2.5` (advisory noted in HANDOFF), caret ranges everywhere.
- **L2** No `app/not-found.jsx`, no `app/error.jsx`; a thrown render inside the workspace leaves an empty main pane.
- **L3** `components/NavRail.jsx:9-29` — 64 px icon rail; labels only in `title`/`sr-only`; `qnetra_active_case` is read but never written, so the rail's "Investigation Graph" always opens the jury case.
- **L4** `investigate/[caseId]/page.jsx:94-97` (`runDilution`, unused), `lib/api.js:575` (`apiUpload`, unused), `hooks/useFileIngest.js:128` (`verifyHash`, unused but it is the only code that would catch M4).
- **L5** `officer/dashboard/page.jsx:173-225` — one search field over id+title only; no paging; no column sort; "Sort by ₹ Exposure" is the only ordering.
- **L6** `lib/api.js:19-42` — no 401 interceptor; `RootShell` only checks that a token string exists.

---

## Screens I could not check by running them

Everything below is **UNVERIFIED** as behaviour; the findings above come from source only.

- Sign-in, dashboard, queue and dispatch visually — no dev server was started.
- The graph's real layout, refit on resize, and the reveal animation at 1366×768 and 1920×1080.
- Whether the live `cose-bilkent` layout holds for the seeded cases (6–9 nodes each). No large-trail case exists in the seed, so **performance on 200+ node data is untested** — the code disables edge labels above 200 nodes and animation above 120, which suggests it has never been exercised.
- The dossier modal's iframe print path in Chrome.
- Citizen OCR (`tesseract.js`) and speech input/output in a real browser.
- Contrast measured with a tool; my comments are from colour values (`#94a3b8` on `#0D1322`, small text).
- Any screen against a running FastAPI host — so whether C1/C2/C9 reproduce exactly is inferred from code paths, not observed.

---

## Product gaps, ranked by how much they block an investigator

1. **No case as a record.** There is a queue table and a graph, but no case page with status, complainant, assigned IO, court dates, and a timeline of actions. Everything is per-screen and ephemeral. This is the largest gap: an investigation is a record, not a set of views.
2. **No investigation notes / case diary.** Nothing an officer writes survives a refresh except an audit string. A cyber-cell case needs dated notes, and they need to be part of the record.
3. **No usable case linkage.** `GET /api/v1/cases/{id}/correlations` exists and is never called. Shared mule wallets across cases are the single most valuable output of a system like this, and the UI has no screen for it.
4. **No evidence viewer.** Evidence is a filename and a hash. An officer cannot open the statement, read a row, or jump from a graph hop to the source transaction. That breaks the trace-to-source loop the graph advertises.
5. **No notice lifecycle.** "Dispatch" writes text into a `<pre>`. There is no addressee record, no sent/served state, no acknowledgement, no follow-up deadline, no archive of what was issued for which case.
6. **No report management.** One dossier button. No list of generated reports, no re-issue, no version comparison, no download of the ledger as an exhibit.
7. **No watchlist / re-check.** Nothing monitors a wallet, UPI or UTR after the case is opened; new transactions on a flagged mule are never surfaced.
8. **No exportable work product.** No CSV/PDF of the graph or timeline, no printable case summary. The only export is the dossier.
9. **No cross-case identifier search.** `CommandBar` scores a single wallet. An IO cannot ask "which case does this UTR belong to?" — the most common first question in a cyber cell.
10. **No access report in the UI.** `GET /api/v1/dashboard/access-report` exists and is unused, so "who opened this case" is not answerable from the product.
11. **INR↔USDT conversion is invented** (`amount_inr / 90` in `citizen.py:147`), and nothing shows the rate, date or source. Every crypto total in the UI inherits that.
12. **No regional language for the officer side.** Six languages exist for the citizen (`lib/translations.js`); the officer workspace is English-only, which is where most Indian cyber-cell staff actually work.
