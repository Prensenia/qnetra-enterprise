# Live audit — Wave 3

- Date: 2026-12-12
- Backend: `http://127.0.0.1:8000` (uvicorn, postgres `q-netra-postgres-1`), `/health` = `ok`
- Frontend: `http://127.0.0.1:3000` (next dev, `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000`)
- Browser: local Chromium, 1440×900 then 360×800
- Accounts: admin@cybernautics.in, victim.demo@citizen.in

## Steps

| # | Step | Viewport | Result | Evidence |
|---|---|---|---|---|
| 1 | Officer login | 1440×900 | PASS | `01-officer-login-1440x900.png`; `POST /api/auth/login` 200, landed `/officer/dashboard` |
| 2 | Case list | 1440×900 | PASS | `02-case-list-1440x900.png`; `GET /api/v1/dashboard/summary` 200 after fix F1 |
| 3 | Open one case | 1440×900 | PASS | `03-case-open-1440x900.png`; graph and audit trail 200 |
| 4 | Graph renders | 1440×900 | PASS | 6 entities, 5 hops drawn; canvas present |
| 5 | Risk inspector | 1440×900 | PASS | `04-risk-inspector-1440x900.png`; shows `UNSCORED — NO LIVE ON-CHAIN FEED` with basis |
| 6 | Section 63 export and hash | 1440×900 | PASS with note | PDF 200, 6903 bytes; hash on the PDF `e4341b10a765fe389b1548ec87fdc2af4844793bbffe8e0383fa774fe9c592d9`. Chromium's PDF plugin renders no pixels in a screenshot, so `05-sec63-report-1440x900.png` shows the viewer frame only. First attempt returned 409 (no evidence attached) — correct guard; attached the sample CSV, then 200. |
| 7 | Citizen complaint submit | 1440×900 | PASS | `09-citizen-complaint-receipt-1440x900.png`; case `CYB-2026-801` registered |
| 8 | Empty complaint send | 1440×900 | PASS | `07-empty-submit-inline-errors-1440x900.png`; inline `Describe what happened.`, stayed on step 1, no POST sent |
| 9 | BYOK masked key | 1440×900 | PASS | `10-byok-masked-key-1440x900.png`; Groq key shown as `****8138` plus fingerprint |
| 10 | DPDP acknowledgement blocks save | 1440×900 | PASS | `11-dpdp-ack-blocks-save-1440x900.png`; Save key disabled with a key typed and ack unticked, enabled after tick |
| 11 | 360 layout stacks, no horizontal scroll | 360×800 | PASS | `12-dashboard-360x800.png`, `13-case-360x800.png`; `scrollWidth` 360 = `innerWidth` 360 on both |

## Failures and fixes

- **F1 (fixed): dashboard summary 500.** `GET /api/v1/dashboard/summary` raised `TypeError: unsupported operand type(s) for +: 'float' and 'NoneType'` because one case has `total_usdt: None`. `backend/app/routers/dashboard.py` now sums `c.get("total_usdt") or 0` and the queue rows use the same guard. Retested: 200, queue renders.
- **F2 (open, minor): case page clips its right rail at 1440.** In `03`/`04` the Risk Inspector text is cut at the viewport edge. Content is present in the DOM; the panel does not fit. No page-level scroll bar was measured for it.
- **F3 (open, minor): graph labels clip at 360.** Three.js labels overlap and cut inside the graph panel at 360 px. The page itself does not scroll horizontally.
- **F4 (note): a backend restart ends the officer session.** With no `JWT_SECRET_KEY` in development the server now generates a per-process secret, so an old token gets 401 and the dashboard reports the server did not answer. This is the documented development behaviour, not a defect on a configured deploy.

## Console and network

- No uncaught JS errors after login. Early `ERR_CONNECTION_REFUSED` and CORS entries came from the window between backend restarts; all later requests were 200.
- Requests seen: `POST /api/auth/login` 200, `GET /health` 200, `GET /api/v1/dashboard/summary` 200, `GET /api/v1/cases/CP-CYBER-2026-001/graph` 200, `GET .../audit-trail` 200, `POST /api/v1/ingest/batch` 200, `POST /api/report/sec63-pdf` 200 (409 before evidence), complaint submit produced `CYB-2026-801`.

## Screenshots

1. `01-officer-login-1440x900.png`
2. `02-case-list-1440x900.png`
3. `03-case-open-1440x900.png`
4. `04-risk-inspector-1440x900.png`
5. `05-sec63-report-1440x900.png`
6. `06-citizen-complaint-form-1440x900.png`
7. `07-empty-submit-inline-errors-1440x900.png`
8. `08-citizen-complaint-step2-1440x900.png`
9. `09-citizen-complaint-receipt-1440x900.png`
10. `10-byok-masked-key-1440x900.png`
11. `11-dpdp-ack-blocks-save-1440x900.png`
12. `12-dashboard-360x800.png`
13. `13-case-360x800.png`

## Recheck after the layout and label fixes

| Step | Viewport | Result | Measurement |
|---|---|---|---|
| Case page, right rail | 1440×900 | PASS | `document.documentElement.scrollWidth` 1440 = `window.innerWidth` 1440; Risk Inspector text right edge 1400; no element extends past the viewport. `14-case-1440-after-layout-fix.png`, `16-case-1440-recheck.png` |
| Graph node labels | 360×800 | PASS | Labels wrap inside the canvas; `scrollWidth` 360 = `innerWidth` 360. `15-case-360-after-label-fix.png` |

The earlier clipping was the rail's long fingerprint and hash strings forcing a wider grid. Those strings now wrap and the page container clips only in the same way as the viewport.
