# Claim Audit — 2026-12-24

One row per capability claim in the repo (README, PROJECT_STATE, SPEC, ARCHITECTURE,
citizen/officer pages). Proof was run on a fresh local audit database
(`qnetra_audit_test` in `overhaul-postgres-1`, backend `127.0.0.1:8001`, seeded cases
`CYB-2026-089` and `CP-CYBER-2026-001`) on 2026-12-24. Timings are local Windows
laptop numbers with a warm server; they are not hosted Render numbers. The live
Render/Neon deployment was **not re-verified in this wave** — the fixes apply on
Pranshu's next deploy.

Verdicts: **WORKING** (ran and returned real computed data), **PARTIAL**, **BROKEN**,
**MISSING**, **CLAIM-ONLY**. A row marked "tests only" was proven by the pytest/vitest
suite, not by a manual API call in this wave. The browser UI was not visually reviewed
in this wave; page behaviour is covered by the component tests only.

## Tools and capabilities

| Claim | Where claimed | What the user should see | Status | Proof (24 Dec 2026) |
|---|---|---|---|---|
| Citizen complaint becomes a case and the citizen sees its details fast | README pillar 1, helpdesk, receipt page | Case ID + receipt with triage line built from the complaint's own fields | **WORKING** | `POST /api/v1/citizen/cases` 200, 50.4 ms median of 5; `GET /api/v1/citizen/cases/{id}` 200, 37.0 ms; total 88.1 ms median. `CYB-2026-196` triage read: "3 entities, 2 hops, INR 470000.0; Trail: Victim Account -> timing.suspect@upi -> 0xA7F367e92d11b890; Patterns: none fired on intake graph". No hardcoded ICICI/Paytm text (`case_intel.triage_summary`). |
| Evidence upload, client SHA-256, server re-hash, custody row | README Pillar 1, PROJECT_STATE | Upload receipt with server digest; 400 `TAMPER_DETECTED` on mismatch; write-once row | **WORKING** | pytest `test_dilution_route.py` upload 200 with upload token; `test_sec63_route.py` re-hash table; `test_evidence_*` pass in the fresh-DB run. |
| Audit chain verify (HMAC chain + anchors) | README Pillar 2, dashboard ledger | Verified badge with row counts and anchor check | **WORKING** | `GET /api/v1/audit/verify` 200, 62.2 ms: `verified=true, chain_verified=true, rows=260, keyed_rows=260, legacy_rows=0, anchors_verified=true`; `GET /api/v1/cases/CYB-2026-196/audit-trail` 200, 59.2 ms, entries=10, `chain_verified=true`. |
| Section 63(4) BSA dossier PDF | README Pillar 2, SPEC | Server PDF with Part A/B, SHA-256 table, risk annexure, dilution | **WORKING** | `POST /api/report/sec63-pdf` for `CYB-2026-089` 200, 371.1 ms, 55,933 bytes, `%PDF-1.3`. For `CP-CYBER-2026-001` 409 "No evidence is attached..." (honest refusal). Risk annexure now computes explainable wallet rules at export when none was stored (`case_risk`), prints UNSCORED when no rule fires (`test_intel.py`, `test_sec63_route.py`). |
| Graph view (Cytoscape) from real case data | README Pillar 2 | Nodes and edges from the stored case only, no filler | **WORKING** (API); browser not visually reviewed | `GET /api/v1/cases/CYB-2026-089/graph` 200, 54.3 ms, 14 nodes / 18 edges; `CP-CYBER-2026-001` 38.2 ms, 6 nodes / 5 edges. vitest 95 passed including investigate page tests. |
| Graph drives real work (clusters, centrality, shortest cash-out path, choke point, patterns) | New in this wave; docs/SPEC, GraphIntelligence card | Analytics card tied to the loaded case and choke-point risk | **WORKING** | `GET /api/v1/cases/{id}/graph/analytics` 200: 089 41.9 ms — 1 cluster, path `VICTIM_001 -> UPI_MULE_1 -> CONSOL_BANK -> VASP_ONRAMP -> WALLET_TRON_1 -> MIXER_1`, choke `VASP_ONRAMP` (risk 55), patterns `mixer_exposure, sanctioned_cluster, fan_out_burst, structuring, amount_outlier`; CP-001 49.5 ms — path to `0xMixer_Tornado_Pool`, choke `0xCEX_WazirX_Hot`, patterns `mixer_exposure, bridge_traversal, peel_chain`. |
| Trace / hops | README, `/api/hops` | Hop graph for a wallet out of stored exhibits | **WORKING** | `GET /api/hops/0xA7F367e92d11b890` 200, 58.8 ms, 6 nodes / 5 edges; 089 `VASP_ONRAMP` 46.5 ms, 14 nodes / 18 edges. Tests `test_forensics_paths.py` 16 passed. |
| Risk scoring 70/100 CRITICAL with four reasons | README, narration, dossier | Score, tier and rule points that sum to the score | **WORKING** | New engine `case_graph_rules` (`backend/app/case_intel.py`): `GET /api/risk/0xA7F367e92d11b890` 200, 150.3 ms — 70 CRITICAL, `Mixer exposure 20, Scam-cluster proximity 20, Cross-chain bridge 15, Rapid fan-out 15`. 089 `VASP_ONRAMP` 55 HIGH. Old `UNSCORED` when no live feed is gone; clean wallet with no rule gives 0 LOW (or UNSCORED in the PDF when nothing fired). `test_intel.py` and updated `test_forensics_paths.py` pass. |
| Dilution / taint calculator | README, `/api/dilution/calculate` | Per-hop taint ratio and final ratio; method `proportional_dilution_v1` and one-line reason printed on every output and dossier Annexure IV | **WORKING** | `POST /api/dilution/calculate` 200, 43.8 ms. pytest `test_dilution_route.py` asserts 60% → 36% for one hop and the Annexure IV lines "Initial taint ratio: 60.0%", "Final traceable taint: 36.0%", "Method: proportional dilution - proportional_dilution_v1". |
| P2P / fiat-to-crypto correlation | SPEC `/api/v1/correlate/p2p`, tools page | Candidate pairs with score and limit notes | **WORKING** | `POST /api/v1/correlate/p2p` real body 200, 34.4 ms, `candidate_count=1`, `source=deterministic_engine`. |
| Known-good exclusion | SPEC, known-good route | CLEARED with reason and audit row | **WORKING** (tests only) | pytest `test_known_good_exclusion_clears_risk_with_reason_and_audit` passed: before 0 LOW, after CLEARED with "excluded: verified salary account..." and `MARK_KNOWN_GOOD` audit entry. |
| Keyless on-chain adapters (ETH + TRON) — crypto tracing is live, not yet proven on a real case | README, SPEC onchain route, tools page | Transfers with provider and key source, or a real unavailable reason | **WORKING** | `GET /api/v1/onchain/address/0xd8dA...6045/transfers?chain=ethereum` 200, 1818.3 ms, `available=true, provider=ethplorer, key_source=public, count=9`; TRON `TQn9...bLSE` 200, 983.3 ms, `provider=trongrid, count=0`. Latency is public internet to those providers. |
| Q-Sahayak on-device triage | README pillar 1, helpdesk | Field extraction + deterministic reply with no network egress | **WORKING** | `extractFields` + `buildLocalReply` on "I transferred Rs 2,85,000 from HDFC to wallet TQn9..." averaged **0.03 ms per call** over 200 runs in Node on this laptop (old README claim "178 ms" was not reproduced and is corrected). |
| VASP directory | README, SPEC | VASP list from the server, error with Retry on failure | **WORKING** | `GET /api/v1/vasp/directory` 200, 21.3 ms, 9 entries. |
| Section 94 BNSS legal notice | README, notice route | Notice text generated for the case | **WORKING** | `POST /api/v1/cases/CYB-2026-089/generate-notice` 200, 53.7 ms, 311 chars; CP-CYBER-2026-001 same 200. |
| Webhook ingest | SPEC `/api/v1/ingest/webhook` | One-hop ingest into a case and graph update | **WORKING** (tests only) | pytest `test_dilution_route.py` webhook 200 and node added; `test_intel_api.py` bank CSV auto-map 200 rows=1. |
| Multi-bank CSV normaliser with bank's own headers | README Pillar 2, tools page | Preview + stored rows mapped to canonical columns without typing the bank name | **WORKING** (fixed this wave) | `POST /api/v1/ingest/batch` with `Date,Chq./Ref.No.,Amount,From Account,To Account` and **no** `bank` field: before was 400, now 200, 88.3 ms, `rows=1`, graph gained `ACC_VICTIM_1`/`ACC_MULE_2`. Server `_detect_bank` (≥3 header hits) + tools preview `detectBank`. |
| SMS / receipt autofill | helpdesk page (`parseSMS`) | Fields filled from pasted bank SMS | **WORKING** (tests only) | vitest `citizen-helpdesk.page.test.jsx` 4 passed; not clicked manually in this wave. |
| Dossier | README, investigate page | Server Section 63 PDF only; a failed export shows an error, never a stand-in document | **WORKING** | Same proof as Section 63 PDF (CYB-2026-104 issued a 200 PDF in the browser, preview and download worked). README still claimed an offline A4 HTML fallback; that stale claim was corrected on 2026-12-25 to match the server-only rule. |
| Dispatch, examiner role, timeline | README/SPEC, dashboard + investigate | Role-gated controls; dispatch and timeline from real entries | **WORKING** (tests only) | vitest `officer-dispatch.page.test.jsx` (4), `officer-dashboard.page.test.jsx` (5), `officer-investigate.page.test.jsx` (6) pass; RBAC scope tests in pytest `test_case_access.py` pass on fresh DB. Not clicked manually in this wave. |
| AI agent pre-solves the case for the expert | README, `AssistiveCoPilot`, `/api/v1/officer/ai-agent` | Risk, patterns, overlaps, suggested action, engine name, `ai_used` | **WORKING** (rebuilt this wave) | `POST /api/v1/officer/ai-agent/CYB-2026-089` 200, 64.4 ms: `engine=deterministic_case_intel_v1, ai_used=false, score=85 CRITICAL`, real patterns choke `VASP_ONRAMP`, overlaps `[]`; CP-CYBER-2026-001 38.2 ms, score 70 CRITICAL after aligning with worst-wallet rules. Old fixed "choke point unknown" text is gone. Cross-case overlap uses shared real node ids only; placeholder ids (`VICTIM`, `SUSPECT_UPI`, `SUSPECT_WALLET`, `VASP`) are ignored so unrelated complaints never claim overlap (`test_intel_api.py`, `test_intel.py`). |
| LLM BYOK off by default, no key required | README, settings providers | Providers listed, `llm_enabled=false` without keys | **WORKING** | `GET /api/v1/settings/providers` 200, 40.4 ms: `llm_enabled=false, active_provider=""`, all providers `configured=false`. |
| Latest-generation technology added | New in this wave | Explainable analysis, no hosted/paid dependency | **WORKING** | Explainable graph analytics: connected components, Brandes betweenness centrality, shortest path preferring Mixer → SanctionedCluster → Bridge → Exchange, explainable rule scoring, pattern engine (mixer, bridge, sanctioned cluster, fan-out burst, peel chain, structuring, MAD amount outlier, circular flow), bank-header auto-map. `PyJWT==2.15.1` replaces `python-jose` (CVE-2026-85394) in `backend/requirements.txt` and `app/auth.py`. Trivy on final HEAD: 0 PyJWT findings, 0 npm advisories, 2 LOW Dockerfile HEALTHCHECK warnings, and pip-audit reports only `pillow 13.0.0` CVE-2026-137940 (pre-existing reportlab dependency, not added in this wave). Pillow's upstream advisory names 13.1.0 as the fix, but PyPI listed only 13.0.0 on 2026-12-25, so no fixed release exists yet. Wave 4: `next` 15.5.29 → 15.5.31 and `eslint-config-next` 15.5.31 for the 15 December 2026 Next.js security release; `gitleaks-action` pin moved to v2.3.9. |
| Neo4j wallet graph / Cypher | README architecture, ARCHITECTURE | Optional graph store | **WORKING** (optional; verified 2026-12-25) | Local `neo4j:5.15-community`: `seed_neo4j.py` seeded the demo graph; backend with `QNETRA_USE_NEO4J=1` returned `/health` `graph={enabled:true,status:ok}` and `GET /api/hops/0xA7F367e92d11b890` `source=neo4j` (9 nodes, 8 edges, `case_id=CP-CYBER-2026-001`); `/api/risk/...` returned 70 CRITICAL from `case_graph_rules`. With Neo4j stopped, `/health` reported `graph={enabled:true,status:unreachable}` and hops fell back to `source=stored_exhibits` (6 nodes, 5 edges). Default-off stays `graph={enabled:false,status:optional}`. |

## Claims rejected or cut from the UI

- **Neo4j as a required dependency** — rejected: stored case JSON gives clusters, centrality, paths and risk offline and on the free stack. The driver stays optional and off by default.
- **Default LLM / paid AI key** — rejected: the pre-solve pipeline is deterministic and explainable; LLM stays BYOK and off by default.
- **Graph embeddings / GNNs** — rejected: no labelled training data, unexplainable in a court document, and unnecessary for four-rule scoring and path analysis.
- **Paid chain analytics provider (Bitquery key)** — not required: keyless Ethplorer (ETH) and TronGrid (TRON) work; Bitquery remains optional.
- **Decorative/filler graph** — removed from the claim: every node/edge shown comes from the case document; the analytics card is computed from that same graph (`GET /api/v1/cases/{id}/graph/analytics`).
- **"178 ms Q-Sahayak", "five hops twenty-one minutes", "60% decays to 12% across five hops"** — corrected in README to measured/real values. references to the old browser chain, taint and VASP fallback helper modules were removed because those modules do not exist in the tree.

## True speed numbers (local fresh audit DB, 2026-12-24)

| Flow | Measured |
|---|---|
| Complaint submit (`POST /api/v1/citizen/cases`) | 50.4 ms median of 5 |
| Citizen sees case details (`GET /api/v1/citizen/cases/{id}`) | 37.0 ms median of 5 |
| Submit → details total | **88.1 ms** median of 5 |
| Case load → first intelligence result (graph 45.9 ms + analytics 42.1 ms sequential) | 90.8 ms median of 5 |
| Same two calls started together (app flow) | **47.3 ms** median of 5 |
| Wallet risk `GET /api/risk/{wallet}` | 88–150 ms (CP-001 150.3 ms) |
| AI agent `POST /api/v1/officer/ai-agent/{id}` | 38–64 ms |
| Hops `GET /api/hops/{wallet}` | 46–59 ms |
| Section 63 PDF | 371 ms (55.9 KB, case 089) |
| Audit chain verify | 62 ms (260 rows) |
| Dashboard summary | 54.5 ms |
| P2P correlate | 34.4 ms |
| On-chain keyless ETH / TRON | 1818 ms / 983 ms (public internet providers) |
| Q-Sahayak extract+reply (Node, 200 runs) | 0.03 ms per call |

Not verified: hosted Render/Neon latency and the live deploy (not deployed from this machine); browser visual rendering of the new analytics card.

## Still open for Pranshu

1. Deploy to Render (and Vercel if frontend changed) so the python-jose → PyJWT swap, the new analytics route and the risk/agent engine reach live. Live checks after deploy are not done.
2. Re-run VibeBreaker/Trivy on the deployed image to confirm the python-jose CVE finding is gone in the published artifact.
3. Visual check of the new GraphIntelligence card and On-chain Lookup panel in a browser (dev server was not visually reviewed; `next build` and component tests pass).
4. Neo4j is optional and verified locally on 2026-12-25; it stays off on the deployed pilot and is not claimed as live there.

## Wording review — 2026-12-29

- **Hour one:** docs and pitch now state that the first hour locks evidence, routes to
  1930/NCRP and drafts the bank notice; fund-flow beyond the first hop, mule risk scoring and
  dilution depend on the bank's Section 94 reply and its timeline. Full-trail-in-hour-one
  wording was removed from README, SPEC and the pitch deck.
- **1930/CFCFRMS:** docs and pitch state 1930 already routes a first-hop hold to bank nodal
  officers through CFCFRMS; the Golden-Hour timer is a reminder to call, not a new freeze
  mechanism. The court-stage evidence pack (Section 63(4) dossier, chain of custody,
  defensible taint math) is the lead value; speed is secondary.
- **Evidence authenticity:** uploaded victim statements and claimed amounts are marked
  **claimed by victim** in the victim receipt, helpdesk, money trail and dossier Annexure I
  and V until verified against a bank-signed document or the bank reply.
- **Dilution method:** the method `proportional_dilution_v1` and its one-line reason appear
  on every dilution output (API, calculator) and on dossier Annexure IV.
- **Crypto wording:** docs, pitch deck and the on-chain lookup panel say "crypto tracing is
  live, not yet proven on a real case". No API key is hardcoded or added.

## Wave 4 update — 2026-12-25

- Neo4j optional path re-verified against a real `neo4j:5.15-community` container (row updated above).
- `next` 15.5.29 → 15.5.31 and `eslint-config-next` 15.5.31 for the 15 December 2026 Next.js security release. `gitleaks-action` pin moved to v2.3.9.
- README corrected: there is no client-side offline demo. Demo sign-in is a server session from the API demo route and shows an error when the API is unreachable. README no longer claims browser-side chain recomputation, a `demoRisk()` helper or an offline demo in `lib/api.js`.
- `/demo-login` stays public by design: with demo mode off the API refuses (403), the Next route passes the refusal through, and `GET /api/demo-login` reports `{enabled:false}`. `frontend/tests/demoLogin.test.js` only matches source text with a regex; it makes no network call.
- `pillow` 13.0.0 CVE-2026-137940: upstream names 13.1.0 as the fix, but PyPI has only 13.0.0 as of 2026-12-25; accepted risk stays.
