# Risk scoring and labels — what the score means

This note explains the wallet risk score in `backend/app/case_intel.py`
(`score_wallet`) and the case pre-solve (`analyze_case`). Any investigator or
reviewer should be able to read a score and see why it came out.

The score is an analytical lead, not a finding of guilt. It is deterministic:
the same stored graph always gives the same number, and every point names the
factor and the evidence it used.

## 1. Two rules for the design

1. **No absolute coin amount.** No factor uses "10 ETH" or "1 crore" as a
   threshold. Every flow factor is a ratio, a count or elapsed time, so the
   same trail shape scores the same for ETH, BTC, USDT or INR and at any case
   size. Fiat is used only through the victim amounts already stored in that
   same asset; the engine never converts between assets because it has no
   price feed.
2. **Material flows only.** A flow below 1% of the victim's traced funds in
   that asset is not material (`MATERIAL_SHARE = 0.01`). This keeps dust and
   tiny transfers LOW without a magic amount.

## 2. Factor table

All factors are additive and capped at 100. Bands are LOW below 20,
ELEVATED 20–44, HIGH 45–69, CRITICAL 70 and above.

| Factor (`score_breakdown` key) | What it measures | Points and threshold | Why the threshold |
|---|---|---|---|
| Mixer exposure (`mixer_exposure`) | a Mixer node is reachable from this wallet | +20 | funds can be mixed past tracing |
| Scam-cluster proximity (`scam_cluster_proximity`) | a reachable node has a CRITICAL recorded tier or a SanctionedCluster type | +20 | funds touch a known-bad cluster |
| Cross-chain bridge (`bridge_traversal`) | a Bridge node is reachable | +15 | value leaves the chain being traced |
| Rapid fan-out (`rapid_fan_out`) | two or more same-asset outgoing transfers within 120 seconds | +15 | classic split-and-run behaviour |
| Victim funds moved out (`victim_funds_moved`) | share of the victim's traced funds in one asset that left through this wallet: (victim-origin inflow ÷ victim's traced funds) × (onward outflow ÷ wallet inflow) | +10 at 5%, +20 at 25%, +30 at 60% | most of a victim's money passing through one wallet is strong evidence of a mule or taker |
| Distance from victim (`distance_from_victim`) | addresses in the shortest chain from the victim; direct transfer is 2 addresses and scores 0 | +5 per extra address beyond direct, capped at +15 | each extra address is another deliberate step away from the victim |
| Pass-through (`pass_through`) | onward outflow ÷ recorded inflow, same asset; money returned to a victim or to the wallet's own funder is excluded | +5 at 50%, +10 at 90% | a wallet that keeps almost nothing is a conduit, not an end holder |
| Fast transfer after victim receipt (`timing_after_victim`) | elapsed time from victim funds arriving to the first onward transfer, only when the wallet is linked to a victim | +15 within 1 hour, +10 within 24 hours, +5 within 7 days | fast movement after a theft is a layering signal; slow holding is less so |
| Choke-point role (`choke_point_role`) | this wallet is the graph choke point (highest betweenness, degree at least 2, betweenness above 0) | +10 | it is where funds can be stopped with one notice |
| Split-and-merge layering (`split_merge_layering`) | this wallet pays 3 or more distinct addresses and at least 2 of them send value to a common address within 2 edges | +15 | layering by splitting then merging is hard to explain as normal routing |
| Linked to named person (`person_link`) | a `case_persons` record with role `suspect`, `mule` or `buyer` names this wallet in `linked_node_ids` | +5 | a named person link supports the graph evidence; +5 alone is below the ELEVATED band of 20 and never decides the tier. An `exchange` person adds nothing |
| Scam pattern support (`scam_pattern_support`) | matched patterns from the case pattern library (`backend/app/data/scam_patterns.json`), with concrete evidence | pattern weights added, then capped at 10 | supportive only: the cap is below the ELEVATED floor of 20, so pattern matches alone cannot move a LOW case out of LOW or decide HIGH/CRITICAL. Detail: `docs/SCAM_PATTERNS.md` |

The person-link factor comes from the case's person records (`case_persons`,
see `docs/MONEY_TRAIL.md`), not from the graph. It is categorical and
supportive only: the same wallet link adds +5 in every case, whatever the
asset, amount or case name, and cannot change a tier by itself.

The scam-pattern factor comes from the pattern library and matcher described in
`docs/SCAM_PATTERNS.md`. Each matched pattern names the exact edge, node,
person or hop and field that matched. All pattern weights together are capped
at 10 points, below the ELEVATED band of 20, and a case with no match gets 0.
The risk API and the case analysis response return the matches as
`scam_patterns` with name, weight and evidence; the Section 63 PDF uses the
same scoring path, so its Basis line carries the same rule and pattern names.
Each stored amount carries `asset` and `decimals`, so no factor guesses a unit;
transfer status is read only from the stored edge `status` field, filled by the
CSV `status` column and the webhook `status` value.

A node marked as a victim (by type, label, role or the `VICTIM` placeholder) is
not scored as a suspect. Victim funds mean value arriving from any address
reachable from a victim node, in the same asset.

If the wallet's asset has no recorded victim inflow or outflow, the
victim-relative factors cannot be computed and are skipped. The flow factors
that do not need a victim link (pass-through, choke-point role, layering) still
apply. Missing data lowers the score; it is never replaced by a guess.

## 3. What the case score does

`analyze_case` adds points for the patterns found in the graph (mixer exposure
30, sanctioned cluster 20, bridge 20, fan-out burst 15, split-and-merge layering
20, pass-through chain 10, round-trip flow 5, repeated similar amounts 5, amount
outlier 5). The case score is never lower than the worst wallet rule score on
the same graph, and the difference is shown as its own reason line.

## 4. Labels: routing, pass-through and layering

- **Round-trip flow** (`round_trip`): a directed cycle that returns value to an
  earlier address. A router or swap round-trip is normal routing by itself and
  the pattern text says so. It is not called layering and earns no layering
  points.
- **Pass-through chain** (`peel_chain`): a single-file chain of addresses where
  each sends to the next. The old "layering chain" label was removed because a
  simple chain can be a normal payment path.
- **Layering (split then merge)** (`split_merge_layering`): the rule in the
  table above. Only this split-and-merge structure earns layering points.

## 5. Hops and edges

- A **hop** is an address in the chain.
- An **edge** is one transfer between two addresses.

The API reports both: `/api/hops/{wallet}` returns `hop_count` (addresses) and
`edge_count` (transfers); `/api/risk/{wallet}` returns `traced_hop_count` and
`traced_edge_count`. The `hop_limit` parameter is the depth limit in edges.
The Section 63 PDF prints "Chain address N" for dilution steps, and UI tables
call the transfer rows edges.

## 6. What the score does not claim

- It is not a finding of guilt, a balance, or a live chain measurement. It
  scores only the stored case graph.
- It does not convert between assets or use a price feed.
- It does not see history outside the stored edges. A wallet with no stored
  link to the victim will not earn victim-relative points.
- It does not claim a threshold is a legal threshold. Thresholds are
  investigative priorities and are stated so a reviewer can challenge them.
- A high score is a reason to look and to verify; a low score is not a
  clearance unless a known-good exclusion was recorded.
