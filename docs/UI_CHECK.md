# UI check — 2026-12-11

Method: real Chromium (Playwright 1.66, chromium-1259) against the local stack —
FastAPI on `127.0.0.1:8000` with the local Postgres and seed data, Next.js dev on
`127.0.0.1:3010`. Each page was opened at 1366x768 and 1920x1080, the console and
every failed request were captured, and every image was looked at.

Images: `docs/screenshots/<page>-<width>x<height>.png` (20 files).
Machine report: `docs/screenshots/report.json` (and `report-reshoot.json` for the
pages that were re-shot after a fix).

Result: **20 of 20 pages render clean at both sizes.** No console error and no
failed request, apart from the deliberate 404 page.

| # | page | 1366 | 1920 | verdict |
|---|---|---|---|---|
| 1 | `/login` | clean | clean | Renders. Sign-in card, demo disclosure and the role note are inside the viewport; nothing cut off. |
| 2 | `/officer/dashboard` | clean | clean | Renders. Four KPI cards, case queue with risk chips, SLA column and both action links. Status pills say PostgreSQL / Connected FastAPI. |
| 3 | `/officer/investigate/CYB-2026-089` | clean | clean | Renders. Graph draws, a node is selected and the risk inspector shows type, KYC status, score 10/100 (LOW), rule breakdown and next action. Legend matches the node colours. |
| 4 | audit timeline (`/officer/investigate/...`, Chronological Timeline panel) | clean | clean | Renders. Hops are in ascending time order, each gap is shown (`+120 sec`), and the dilution panel above is visible. |
| 5 | `/officer/tools` | clean | clean | Renders. Wallet scorer, dilution calculator, evidence ingest and the scoring table fit; no overlap. |
| 6 | `/officer/cases/CYB-2026-089/dispatch` | clean | clean | Renders. Addressees and attached evidence come from the case; the send and packet buttons are present. |
| 7 | `/citizen/helpdesk` | clean | clean | Renders. Golden-hour timer, language row, step tabs and the form are readable; the panel scrolls, nothing is clipped at the edge. |
| 8 | `/citizen/case-submitted/CYB-2026-101` | clean | clean | Renders. Case id, digest, IST timestamp, freeze card, next steps and the download button are all present. |
| 9 | `/citizen/my-cases` | clean | clean | Renders. Two owned cases, each with the reserve-bank timeline and three download buttons. |
| 10 | `/officer/this-page-does-not-exist` | expected 404 | expected 404 | The custom `not-found.jsx` renders with a way back. The only console line is the 404 of the document itself, which is correct. |

## What was broken and what was fixed

**The audit ledger said "digest or link mismatch" on every row.** The cause was
real: the ledger is one global chain, but a case view is a *filtered* slice of
it. Two visible rows can have another case's rows between them, so the row's
`prev_hash` points at a row that is not in the response, and the browser checked
it against the wrong predecessor.

Fix (smallest): `GET /cases/{id}/audit-trail` now sends each row's expected
predecessor, `expected_prev_hash`, computed from the whole ledger in chain order
(`timestamp_utc`, `id`); `frontend/components/organs/AuditTrailTable.jsx` checks the row's digest and that
field. Files: `backend/app/routers/cases.py`, `frontend/components/organs/AuditTrailTable.jsx`,
`frontend/components/organs/AuditTrailTable.jsx`. Re-shot and confirmed: the
badge reads `[✓] SERVER CHAIN RECOMPUTED` and every row reads "digest recomputed,
link matches". Checked on three cases (196 / 1 / 1 rows) with an independent
Python recompute: no bad row.

**Two smaller fixes from the same session, both re-shot clean:**
- `/citizen/helpdesk`: the demo preset dropped `complainant_name`, `mobile` and
  `city`, which turned three controlled inputs uncontrolled and logged a React
  warning. The preset now carries every field the form binds.
- `/officer/tools`: the evidence-ingest caption claimed "100% client-side · no
  upload", which is false since the ingest persists on the server. It now says
  "hashed on this device, then sealed on the server".

## Re-check of the five items open from the last pass

| item | verdict |
|---|---|
| Timeline order | Real: ascending, with `+120 sec` between hops and "Elapsed from previous hop". |
| Dilution states | Real: `Calculating…` while pending, a red `role="alert"` on failure, disabled button while pending. |
| VASP directory notice | Real: the page calls `/api/v1/vasp/directory`, and on failure says "The server did not answer. Showing the bundled copy." The inspector shows "KYC status: not returned by the engine". |
| 12 px body text | Partly. Officer body copy is 12 px. 19 labels, chips and buttons are still 9–11 px (`text-[9px]`–`text-[11px]` in Narrator, QSahayakBot, DemoOverlay, the helpdesk labels, the login hint, one Fit button). They are labels, not body copy. Recorded as open in `docs/PROJECT_STATE.md`. |
| 404 and error pages | Real: `app/not-found.jsx` and `app/error.jsx` exist; the 404 page renders inside the shell with a back link. The error page was not triggered on purpose. |

## Known, not fixed

- The dev database holds test cases filed by earlier checks (`CYB-2026-102` …
  `CYB-2026-167`, ₹0.0L each). The dashboard counts them honestly; they are test
  rows, and case data is not deleted here.
- `my-cases` prints the raw case title ("Pig-Butching") and `₹285000` without a
  thousand separator. That is stored data plus formatting, not a layout bug.
- The "Download BNSS Sec 106 / Sec 503 Restoration Packet" label needs a legal
  check on the section numbers before the pilot. Not changed here.
- On pages that make no API call (tools, 404), the top-right pill stays at
  "Checking…" and the SANDBOX chip stays visible. Cosmetic.
- The receipt calls its digest of the case record "SHA-256 Evidence Hash". It is
  a digest of the case, not of an evidence file; the wording is in six
  translations and needs a legal review, not a silent edit.
