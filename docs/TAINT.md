# Taint and dilution — formula, assumptions and limits

This note describes the arithmetic used by `backend/app/onchain.py` and
`backend/app/graph_store.py`. It is cited from `docs/india/01-money-flow.md`
(item 6) and `docs/india/04-evidence-court.md` (item 49).

Method name: `proportional_dilution_v1` (proportional dilution). Reason: the
pre-balance is treated as clean, so each receipt splits the tainted amount by
the balance it joins. The method name and this reason are returned on every
dilution output and printed in dossier Annexure IV; FIFO or LIFO would give a
different ratio. Uploaded victim statements and claimed amounts are **claimed by
victim** until verified against a bank-signed document or the bank reply.

## 1. The formula

When a tainted amount arrives in an account that already holds a clean balance:

```
tainted_amount = received_amount x prior_ratio
balance_after  = pre_balance + received_amount
new_ratio      = tainted_amount / balance_after
               = (received_amount x prior_ratio) / (pre_balance + received_amount)
free_amount    = balance_after - tainted_amount
```

- `prior_ratio` is the tainted share of the funds that arrived (0 to 1).
- `pre_balance` is the balance already sitting in the receiving account before
  this receipt; it is treated as clean.
- The tainted **amount** stays the same across the hop; only its **share** of
  the larger balance falls.
- If `pre_balance + received_amount == 0`, the ratio is unchanged.
- An input outside its range (ratio not in 0..1, negative balance or negative
  receipt) is rejected, never silently clamped.

Worked example: ₹1,00,000 of tainted money (ratio 1.0) lands in an account that
already holds ₹2,00,000. `tainted_amount = 1,00,000`, `balance_after =
3,00,000`, `new_ratio = 1/3 = 33.33%`, `free_amount = ₹2,00,000`. Only ₹1,00,000
is tainted; the clean ₹2,00,000 is not.

## 2. Multi-hop graph trace (`trace_taint`)

The graph tracer splits a node's received taint across its real outgoing edges
of the same asset, in proportion to each edge amount:

```
share(edge) = received_taint(asset) x amount(edge) / total_outflow(asset)
```

A node is expanded once, at its shortest hop; an edge is followed once; a hop
limit (default 6) stops the walk and reports the held taint at the boundary.
Because every unit of taint leaves a node once, the sum of terminal holdings
equals the source outflow (a diamond does not double count). Assets are kept
separate: INR taint is never added to USDT taint.

## 3. Assumptions and limits — what this does not prove

1. **Pre-balance is treated as clean.** If the account already held tainted
   money from another victim, this formula understates the taint. The
   alternative (FIFO or last-in-first-out) can give a different ratio; the
   choice is a documented policy, not a mathematical necessity.
2. **It is not a court finding.** Under BNSS s.107(4) a Magistrate attaches
   property found to be proceeds of crime; PMLA s.24 shifts the burden once the
   predicate offence and proceeds are shown. The ratio is an analytical aid to
   support an application, not proof of ownership or guilt.
3. **It depends on the input records.** If a hop's bank or chain record has no
   stored exhibit, the hop is alleged, and the tainted figure inherits that
   weakness. A hash proves a file did not change after upload, not that a
   victim's statement or claimed amount is true; verify those against a
   bank-signed document or the bank's Section 94 reply.
4. **It does not convert assets.** INR and USDT totals stay separate; a
   conversion needs a declared rate with source and date.
5. **It does not handle mixing services.** Past a mixer, bridge or privacy coin
   the trace stops with a reason instead of inventing a continuation.

## 4. Legal framing (India)

- Freeze/attachment: BNSS 2023 s.106 (seizure and report to Magistrate),
  s.107(1) application with SP/Commissioner approval, s.107(2) 14-day
  show-cause, s.107(4) attachment of proceeds of crime, s.107(6) rateable
  distribution to victims, s.107(8) forfeiture of unclaimed surplus.
- Production of bank/exchange records: BNSS 2023 s.94.
- Money laundering: PMLA 2002 s.3 (offence), s.5 (provisional attachment by
  ED), s.17 (search and seizure), s.24 (burden of proof).
- Court proof of the electronic records behind the numbers: BSA 2023 s.63(4)
  and the Schedule certificate (Part A and Part B, hash report).
