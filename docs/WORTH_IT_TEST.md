# Worth-it test on a real past case: WazirX hack, 18 July 2024

**Verdict: WORTH IT WITH FIXES.**

Q-Netra did the real investigator work on real public on-chain data: it
ingested live-fetched Ethereum transfers as a hash-pinned exhibit, built the
graph, named the attacker main receiving address as the choke point, traced a
15,290 ETH move out of it, produced a 2-page Section 63(4) dossier, and the
audit chain and anchors verified. It cannot yet be sold as-is for two reasons:
the keyless Ethereum adapter did not return the victim wallet's outgoing
history (so the 18 July theft sweep was not traced), and the risk/reporting
labels mislead on normal exchange and router traffic.

Test date: 2026-12-26. Repo: `D:\Q-Netra-Live\overhaul` at `24640b2`, branch
`overhaul`. Database: **local dev database `qnetra_dev` only** (case id
`WI-2024-0718-WAZIRX`, title "WazirX hack 18 Jul 2024 (public data test)";
local test user `worthit.tester@qnetra.test`). No live or hosted database was
touched. No deploy. Case facts come from the public research brief in
`wazirx-case-research.md`; the on-chain rows come only from Q-Netra's own
adapters.

## 1. What was built in the local dev DB

- Case `WI-2024-0718-WAZIRX`: complainant Zanmai Labs Pvt Ltd (WazirX);
  suspects recorded in the case facts: SK Masud Alam (arrested Nov 2024),
  M Hasan (named in chargesheet), unknown main attacker; FIR 5 Aug 2024, PS
  Special Cell, Lodhi Colony (BNS and IT Act); court note (Delhi court, May
  2025); recovery note; 11 source links.
- Wallets: victim multisig
  `0x27fD43BABfbe83a81d14665b1a6fB8030A60C9b4` (node id lowercase from the
  fetched rows, label in checksummed form); attacker main receiving address
  `0x04b21735E93Fa3f8df70e2Da89e6922616891a88`.
- Q-Netra has no person/suspect entity type. The suspects, FIR, chargesheet
  and court facts live in the case description and case metadata only; they do
  not appear on the graph or in the PDF.

## 2. Real on-chain data through Q-Netra's adapter

Provider: keyless public Ethplorer (`fetch_address_transfers`, chain
`ethereum`; `key_source: "public"`; no API key configured).

Command proof (API and adapter, 2026-12-26):

```
victim   ethplorer available=True count=199  "199 transfer(s) returned by ethplorer"
attacker ethplorer available=True count=176  "176 transfer(s) returned by ethplorer"
```

What the fetched rows actually contain:

| | victim wallet | attacker address |
|---|---|---|
| rows fetched | 199 (99 ETH, 100 token/spam) | 176 (77 ETH, 99 token) |
| outgoing rows | **0** | 43 |
| incoming rows | 199 | 133 |
| date range | 2024-07-15 .. 2026-10-19 | 2024-07-18T06:31:47Z .. 2026-10-19 |
| rows naming the other wallet | 0 | 0 |
| largest ETH row | 0.8546 ETH (incoming) | **15,290.0 ETH outgoing on 2024-07-22T08:34:23Z** |

The largest real row is the attacker's move of 15,290 ETH to
`0x58d3b2fd2ce20a7149244d7e34d18b9b55448e7a` in tx
`0x6c76868294743ebafc66ef3ffd281c3f9974ef2277e127e288b9675b1d9d97fb`.
The fetched attacker rows also include token swaps on 2024-07-22 (ENA, AVA,
ADX, OGV, MASK, WAXP, ... with raw token units), followed by small native ETH
moves of 4.5, 4.4537, 4.1596 and 4.0 ETH between the attacker and two
counterparties.

**The 18 July first sweep of 15,298.16 ETH (about USD 52.6M, 06:20 UTC) is not
in the fetched data.** The keyless adapter returned the latest activity on
each address, and the victim multisig's outgoing history (and the attacker's
incoming from it) fell outside that window. The adapter calls itself capped at
100 transfers, yet returned 199 and 176 rows; the `limit` parameter was not
applied to the merged result.

## 3. The investigator flow, with command output

Exhibit: `wazirx-public-onchain-eth-transfers.csv`, 176 real native ETH rows
from both addresses (deduplicated, real tx hashes in `utr`), 38,750 bytes,
SHA-256 `9451ea16941a0b8234924983761a2c44a0e262effba8f9ac1d889ad84c3bd242`.
Token rows were not imported: the ingest schema has no token decimals, so raw
token units would distort amounts (reported from token contracts, e.g. POPE
6.56e15 units). This is a limitation, not cleaned data.

| Step | Result |
|---|---|
| Ingest (`POST /api/v1/ingest/batch`) | 200, `{"status":"ok", "rows":176}`, evidence id `ac710519-...`, server hash matched client hash |
| Repeat ingest of the same file | 200, `{"status":"duplicate", "rows":0}` |
| Graph | 132 nodes, 176 edges, 1 evidence object |
| Graph analytics | choke point = attacker address `0x04b21735...` (betweenness 0.011333); clusters 89 and 43 nodes; patterns: fan-out burst, structuring, amount outlier, circular flow |
| Case analysis (`POST /api/v1/analyze/WI-2024-0718-WAZIRX`) | risk 45 / 100 HIGH; reasons: Rapid fan-out +15, Repeated similar amounts +5, Amount outlier +5 ("largest 15290 ETH against median 0.039634"), Circular flow +10, Layering depth +10 ("176 hops recorded") |
| Hops from victim wallet | 99 inbound hops/edges, 0 outbound, totals `{}` (only incoming dust/airdrop rows exist) |
| Hops from attacker, 3-hop cap | 80 hops / 83 edges, totals `{"ETH": 15302.253316}` |
| Risk from attacker | 15 / 100 LOW, only rule "Rapid fan-out" (+15) |
| Risk from victim | 0 / 100 LOW, no rule fired |
| Correlations | `[]` |
| Section 63 PDF (`POST /api/report/sec63-pdf`) | 200, `application/pdf`, 56,194 bytes, 2 pages |
| Audit chain (`GET /api/v1/audit/verify`) | `verified: true`, `chain_verified: true`, `anchors_verified: true`, 1,482 rows and 1,482 anchors all matched, 0 unanchored |

PDF text (after the fix below): case id, title, target wallet, mandatory
disclaimer ("analytical lead, not a final finding of guilt ... Section 94
BNSS 2023"), Part A IO declaration, Part B examiner certificate, Annexure I
with the evidence SHA-256, Annexure III "Composite risk score: 15/100 (LOW)"
with the rule basis, chain-verification block, and Annexure V "verified / not
verified" list. The PDF does not mention the suspects, FIR or chargesheet,
because those are not case-graph data.

## 4. Comparison with independent published analysis

Published figures come from the public brief (Crystal Intelligence, TechCrunch,
The Crypto Guardian, court reporting): first sweep 15,298.16 ETH (about USD
52.6M) at 06:20 UTC on 18 July; total about USD 230-235M (about INR 2,000
crore, about 45% of exchange crypto assets); Etherscan labels 27 addresses as
"WazirX Exploiter".

| Question | Answer from this test |
|---|---|
| Same flow? | **No, not the theft sweep.** The 18 July victim-to-attacker flow is absent from the fetched adapter data. Q-Netra did find a later, different flow: the attacker's 15,290 ETH transfer on 22 July to `0x58d3b2...`, plus dust fan-out. |
| Right amounts? | Only for the fetched move: 15,290 ETH traced (total outbound 15,302.253316 ETH including dust). The published first-sweep 15,298.16 ETH and the USD 230-235M total were not produced or reproduced by the tool. |
| Right hop count? | Not comparable. The tool reported 80 hops / 83 edges for the attacker at a 3-hop cap; its "176 hops recorded" case rule is actually the edge count. No independent hop count is in the brief. |
| Same attacker cluster? | Only one of the 27 Etherscan-labelled addresses (the main receiving address) was tested. The 27-address label list was not in the brief and was not fetched. Q-Netra's clustering put 89 nodes in the attacker's component but did not name it as the WazirX exploiter cluster. |
| Same timeline? | Partly: the tool timed the 22 July 15,290 ETH move from real timestamps; the 18 July 06:20 sweep date/time was not found in the data. |

## 5. Honest judgement on the five questions

1. **Does it do the job an investigator needs?** For custody and court work,
   mostly yes: hash-pinned exhibits, an append-only keyed audit chain with
   independent anchors, a real Section 63 dossier with the computed digest and
   a verified-chain statement, and repeat ingest is refused as a duplicate. For
   on-chain tracing from public data, not yet: without a keyed explorer the
   main flow from the victim wallet cannot be fetched, and the victim "trace"
   is 99 inbound dust transfers with no outbound path.
2. **How much time would it save?** On this case the custody paper trail
   (exhibit hash, ledger, PDF, verification) took minutes of API calls instead
   of hours of manual hashing and drafting. That is the real saving. On the
   tracing side it saved little here, because the key link was not fetched and
   an analyst still has to open Etherscan or a paid tracer for the 18 July
   sweep.
3. **What is missing?** A keyed Ethereum explorer adapter (Etherscan, or a
   provider that returns full history with no latest-N truncation) so outgoing
   history is complete; a suspect/person entity for accused, FIR and chargesheet
   data; token decimal handling; the 27-address label list; a complete
   transfer-amount unit model (ETH is stored in a field named `amount_usdt`);
   and a clear "partial data" warning when the adapter returns less than the
   full history.
4. **What is wrong or misleading?** (a) A pasted checksummed address returned
   0 hops and UNSCORED, and the PDF printed "No scored entity was named";
   the case stored lowercase ids, so the lookup missed. **Fixed in this round.**
   (b) The attacker who moved 15,290 ETH scores 15/100 LOW, lower than the
   case score 45 HIGH; the rule set only fired "Rapid fan-out" on it. (c) The
   "Circular flow" rule flagged real DEX/router round-trips (4.4537 ETH out to
   `0x1957a4...`, 4.5 ETH back; 4.1596 ETH out to `0x6ea4cd...`, 4.0 ETH back)
   and "Repeated similar amounts" flagged near-equal 0.9 ETH transfers as
   smurfing — normal router/refund behaviour labelled as layering. (d)
   "Layering depth: 176 hops recorded" counts edges, not hops. (e) The adapter
   ignored `limit=100` and returned 199/176 rows.
5. **Would its output stand in an Indian court?** As a Section 63(4)
   certificate with the evidence hash, the examiner/IO declaration and the
   chain-verified block, yes as a supporting certificate — and the PDF is
   honest about what is NOT verified (caller-supplied names, no DSC embedded,
   risk values not independently validated, evidence rows "alleged" unless
   backed by provenance). It would not stand as a complete investigation
   report: it has no persons, no FIR, no chargesheet and, on this data, no
   proven path from the victim wallet. The IO and examiner must still sign the
   printed copy and attach their DSC.

## 6. Bugs found by the test and fixed in this round

1. **Wallet lookup failed for checksummed addresses.** `graph_store.py`
   matched node ids case-sensitively, so `/api/hops/` and `/api/risk/` for
   `0x04b21735E93Fa3f8df70e2Da89e6922616891a88` returned 0 hops / UNSCORED
   while the lowercase form returned 80 hops / 83 edges. Fixed in
   `_resolve_wallet_node` (case-insensitive id and label match); test
   `test_checksummed_wallet_address_resolves_a_lowercase_node_id` in
   `backend/tests/test_wallet_scope.py`.
2. **The Section 63 PDF missed the risk row for a checksummed target.**
   `reporting.py` `case_risk()` matched ids case-sensitively and printed "No
   scored entity was named for this export". Fixed the same way; test
   `test_sec63_case_risk_matches_a_checksummed_wallet_address` in
   `backend/tests/test_round2.py`. Re-run after the fix: hops 80 / 83 edges,
   risk 15/100 with the "Rapid fan-out" basis in the PDF, audit chain still
   verified.

Not fixed (reported, by design or out of scope): the adapter `limit`
overshoot; ETH stored under `amount_usdt`; risk-rule false positives on
router round-trips; "176 hops" wording; missing suspect entity; token
decimals.

## 7. Must fix before selling to a police cyber cell or a bank

1. Ethereum history adapter with a key: full outgoing and incoming history,
   no silent latest-N truncation, and an explicit "history was truncated"
   marker in the case and PDF.
2. Risk calibration for on-chain flows: an address with 15,290 ETH outflow
   must not score 15/100 LOW; stop flagging router round-trips as circular
   flow and near-equal dust as smurfing; fix "hops" to mean hops.
3. A person/suspect entity so accused, FIR, chargesheet and court facts are
   real case records with provenance, not description text.
4. Token decimals and a single amount unit (no ETH in an `amount_usdt` field).
5. Make partial public data visible on the case screen, in analysis and in
   the PDF; never present an empty outbound trace as a clean result.

## 8. What this test could not prove

- Whether Q-Netra finds the same flow, hop count and cluster as Elliptic,
  Crystal Intelligence or Chainalysis: their published hop counts and cluster
  lists were not in the brief, and the 27 labelled addresses were not fetched.
- The 18 July sweep itself: not in the adapter data, so no tx hash, amount or
  path from 18 July was verified by this test.
- The USD values: the tool has no price feed; it works in ETH only.
- Live/hosted behaviour, Render/Vercel deployment, a real court filing, or the
  CBI takeover question.
- Whether the new tests and fixes hold on the live DB; all work was local dev
  DB `qnetra_dev`.

## 9. Files and commands used

- Local test scripts and raw outputs (not committed, outside repo):
  `D:\Q-Netra-Live\worth-it-test\` (`fetched.json`, `wazirx-public-onchain-eth-transfers.csv`,
  `run_flow.py`, `output\` JSONs, `sec63_dossier.pdf`, `sec63_dossier_after_fix.pdf`).
- Committed changes: `backend/app/graph_store.py`, `backend/app/routers/reporting.py`,
  `backend/tests/test_wallet_scope.py`, `backend/tests/test_round2.py`, and this file.
- Check exit codes are listed in the round report, not repeated here.
