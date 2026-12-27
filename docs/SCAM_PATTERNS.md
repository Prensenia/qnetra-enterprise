# Scam pattern library — supportive signals only

Known Indian scam and money-mule tactics are stored as a small data file,
`backend/app/data/scam_patterns.json`. The matcher is
`backend/app/scam_patterns.py`. A pattern is a **supportive signal only**: it
must show the exact row or field that matched, and the total pattern points are
capped so they can never decide the score on their own.

No real case data is stored in the library or the tests. Every example is made
up.

## 1. Pattern table

| Pattern id | Name | What it matches | Tactic tags | Weight |
|---|---|---|---|---|
| `many_small_inbound_credits` | Many small inbound credits | one account gets 3 or more same-currency credits inside 24 hours, each at most 25% of that account's total inflow | structuring, mule_account | 2 |
| `rapid_pass_through_upi` | Rapid pass-through to UPI ID | money arrives and at least 90% of it leaves to a UPI ID (node type `UPI` or a label with `@`) within 1 hour, same asset | pass_through, upi_mule | 2 |
| `mule_accounts_different_names` | Mule accounts under different names | 2 or more person records with role `mule` and different names share a phone, a UPI ID or a bank account | mule_accounts, identity_split | 2 |
| `new_account_big_amount` | New account receiving a big amount | an account with exactly one incoming transfer and no outgoing transfer receives at least 3 times the same-asset case median (case has 2+ edges in that asset) | new_account, big_transfer | 2 |
| `round_amounts_under_limit` | Round amounts just under a limit | 3 or more same-currency amounts sit in the top 5% below a round unit (1,000; 10,000; 1,00,000; 10,00,000) | structuring, below_limit | 2 |
| `failed_attempts_then_success` | Failed attempts then a success | 2 or more transfers with status `failed` from one source and one asset, before a `success` transfer from the same source (status read from the stored edge `status` field only) | repeat_attempt, account_takeover | 2 |
| `rapid_cashout_chain` | Rapid linked cash-out hops | a cash-out hop that follows `previous_hop_id` within 24 hours, same currency, with at least 80% of the previous amount | cashout, rapid_layering | 2 |

Each pattern in the data file carries its id, name, plain description, tactic
tags, the facts/thresholds it matches on, and its weight. The threshold values
are read from `facts` in the data file, not hidden in code.

## 2. What the matcher reads

`match_scam_patterns(case, persons, hops)` reads:

- the case graph edges and nodes (amounts, asset, timestamps, node type, edge
  status);
- the case person records from `case_persons`;
- the case cash-out hops from `cashout_hops`.

It returns a list of matched patterns. Each match has `id`, `name`,
`description`, `tactic_tags`, `weight` and `evidence`. Every evidence item names
the exact item and field:

```json
{"kind": "edge", "id": "small_1", "field": "amount", "value": 100.0}
```

`kind` is `edge`, `node`, `person` or `hop`. A pattern with no concrete row or
field is never returned.

## 3. Cap rule and why it is safe

- Pattern weights are added together, then **capped at 10 points**
  (`cap` in the data file, `SCAM_PATTERN_CAP` in code). Seven patterns weigh 14
  points together, so the cap still holds.
- The score bands are LOW below 20, ELEVATED 20–44, HIGH 45–69, CRITICAL 70+.
  The cap of 10 is below the ELEVATED floor of 20, so **pattern matches alone
  can never move a case out of LOW**, let alone into HIGH or CRITICAL.
- A case with no pattern match gets 0 points and no `scam_pattern_support` key.
- Pattern points are additive with the existing wallet rules. They can support
  an already-elevated case, never decide the tier by themselves.
- The rule is shown as one rule point: `Scam pattern support`, with the matched
  pattern names and evidence in its description. The full match list is also
  returned as `scam_patterns`.

## 4. Where the output is shown

- `GET /api/risk/{wallet}` returns `scam_patterns` (name, weight, evidence) and
  adds `scam_pattern_support` to `score_breakdown` and `rule_points`.
- `POST /api/v1/analyze/{case_id}` returns the same `scam_patterns` list.
- `POST /api/v1/officer/ai-agent/{case_id}` returns it too, from the same
  `analyze_case` engine.
- The Section 63 PDF Annexure III uses `case_risk`, which calls the same
  `score_wallet` with the case persons and hops, so its `Basis` line shows
  `Scam pattern support +N` and the same pattern names when the score is
  computed at export.

## 5. Limits

- Patterns are leads for an investigator to check, not proof of a crime or a
  finding of guilt.
- `failed_attempts_then_success` fires only from the stored edge `status` field.
  The CSV `status` column (see the ingest columns in `docs/SPEC.md`) and the
  webhook `status` value fill it; a row without a status stores `null` and
  never matches. A status kept only in edge metadata is ignored.
- Graph patterns do not read bank statements directly; they read only what is
  stored in the case graph, person records and cash-out hops.
- Thresholds are investigative priorities stated in the data file so a reviewer
  can challenge them.
