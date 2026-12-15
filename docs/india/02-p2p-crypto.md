# 2. P2P crypto — UPI → exchange → USDT → P2P seller → wallet

## 15. Can on-chain USDT be "the same money" as a UPI transfer?
- **Problem:** The officer wants the product to say "this wallet holds the victim's money".
- **Why India:** BSA 2023 s.63 needs an electronic record plus certificate; a correlation between a bank debit and a chain transfer is an inference, not a transfer of title. Banks and exchanges are separate records; no law calls a USDT "the same money".
- **Answer:** Say "consistent with" and "candidate match". List the matching factors, a confidence level and what it does not prove. Never print "proved" or "the same funds".
- **Code:** Correlation output marks every match `hypothesis`, `status: "hypothesis_not_proof"`, and carries a `does_not_prove` list.
- **Status:** solved

## 16. How does timing correlate a bank debit with an exchange deposit?
- **Problem:** The bank shows a debit at 10:31 and the exchange deposit at 10:35; is that close enough?
- **Why India:** Exchanges batch deposits and credit after KYC/AML checks; bank and chain clocks differ. IST vs UTC mistakes create fake matches.
- **Answer:** Store both times in UTC; allow a 0–2 hour window (score higher for ≤30 minutes) with a small clock-skew grace; reject beyond 24 hours.
- **Code:** `backend/app/correlate.py` time score: ≤30 min 40, ≤2 h 30, ≤6 h 15, ≤24 h 5, outside rejected; reason lists the exact gap.
- **Status:** solved

## 17. How does amount correlate when fees and spread change the figure?
- **Problem:** ₹4,70,000 becomes 5,120 USDT after fees; the numbers are not equal.
- **Why India:** Exchange rates, spread, GST on conversion and network fees change the amount; using a guessed rate hides the gap.
- **Answer:** Supply a rate with its source and date, compare within tolerance (≤1% 35 points, ≤3% 25, ≤5% 15, ≤10% 5), and reject above 10%. If no rate is supplied, show the amount match as "not computed".
- **Code:** Engine takes optional `usdt_inr_rate` plus source/date; absent rate gives 0 amount points with a reason, never a guessed rate.
- **Status:** solved

## 18. What is exchange deposit address clustering?
- **Problem:** Many users deposit to one exchange address; the officer wants to freeze it.
- **Why India:** Indian VASPs are reporting entities under PMLA (notification of 7 March 2023) but a hot wallet holds thousands of customers' funds. Freezing a hot wallet hits innocent users and the exchange's ability to operate.
- **Answer:** Tag the address as an exchange deposit/hot wallet; never treat it as the mule's personal wallet; ask the exchange (s.94 BNSS) who deposited and when.
- **Code:** Correlation reason `exchange_deposit_tag` adds points and a warning `do_not_freeze: true`; graph labels hot wallets with the exchange name only when a supplied tag says so.
- **Status:** solved

## 19. How do I get KYC behind an exchange deposit?
- **Problem:** The on-chain wallet has no name.
- **Why India:** A VASP serving Indian users must follow PMLA KYC and record-keeping; a police s.94 BNSS notice to the exchange's nodal/compliance officer can obtain KYC, deposit address mapping, IP logs and bank details. FIU-IND can share information with enforcement agencies.
- **Answer:** Send a s.94 notice with the case id, tx hashes, timestamps and exact address; ask for KYC, linked bank account, IP/device and internal ledger; do not expect an instant answer.
- **Code:** Dispatch notice template includes the legal basis (s.94 BNSS), exact hashes and a response field; evidence upload stores what the exchange sends with its hash.
- **Status:** partial

## 20. What is the P2P seller's position?
- **Problem:** A P2P seller in India receives UPI and releases USDT to a buyer; the seller may be innocent.
- **Why India:** P2P trades between private parties are common on foreign exchanges; if the buyer's UPI is mule money, the seller's bank account may receive tainted funds. The seller may be a victim or a wilful facilitator.
- **Answer:** Treat the seller as "unattributed until KYC and chat records are checked". Request exchange P2P order records, seller KYC and chat; do not freeze the seller's full account without a show-cause.
- **Code:** Correlation treats P2P counterparty as a separate hop; risk reasons distinguish `paid` vs `received`; no automatic freeze flag.
- **Status:** open

## 21. What about internal exchange transfers that never touch the chain?
- **Problem:** The user buys USDT and sells it on the same exchange; no on-chain transfer exists.
- **Why India:** The exchange's internal ledger is the only record; the chain shows nothing. A chain-only trace misses the money entirely.
- **Answer:** Request internal trade and ledger records under s.94 BNSS and PMLA reporting duties; document the gap as "not on-chain".
- **Code:** Engine returns no on-chain candidate and a reason "no on-chain transfer; request exchange internal ledger"; never fabricate a hop.
- **Status:** open

## 22. How do we express confidence without claiming proof?
- **Problem:** A 90/100 score looks like proof to a magistrate.
- **Why India:** The Supreme Court in Arjun Panditrao Khotkar v Kailash Kushanrao Gorantyal (2020) stressed strict proof for electronic records; an algorithmic score is an analytical aid, not proof.
- **Answer:** Use three bands: low (<45), medium (45–69), high (≥70), always with the word "hypothesis" and a "does not prove" list. High is still not proof.
- **Code:** Engine returns `confidence: low|medium|high`, `hypothesis: true`, and a fixed `does_not_prove` array; UI shows the amber hypothesis banner above every result.
- **Status:** solved

## 23. Do address-reuse heuristics create false positives?
- **Problem:** Two transfers from the same deposit address look linked.
- **Why India:** Exchanges reuse deposit addresses for many users and some wallets are shared; a heuristic link is not ownership.
- **Answer:** Score reuse only as a weak signal (10 points), record the exact observation (how many transfers to the same address in the supplied data), and never assert common ownership.
- **Code:** Engine computes `address_reuse` from the supplied transfers only; reason states "appears N times in the supplied data".
- **Status:** solved

## 24. How do bridges and DEX swaps change the asset?
- **Problem:** USDT on Polygon becomes USDT on Ethereum via a bridge, or swaps to another token.
- **Why India:** Each chain and token is a separate record; a bridge is a smart contract, not a bank. A certificate must identify the record claimed.
- **Answer:** Keep each hop's chain and token separate; do not add token amounts across assets; label bridge contract addresses and request contract logs.
- **Code:** Taint engine keeps assets separate per hop and never merges token totals; graph edge carries `asset` and `chain`.
- **Status:** partial

## 25. Can a mixer be traced with certainty?
- **Problem:** A Tornado-style mixer or privacy coin breaks the trail.
- **Why India:** Mixers can be designated under sanctions (UNSC lists implemented by India; OFAC lists used by foreign exchanges) and are a common laundering step; chain analysis through a mixer is probabilistic at best.
- **Answer:** Stop at the mixer, record the deposit tx, request the mixer operator's records if any, and mark downstream as "unattributed". Do not guess a withdrawal.
- **Code:** Node type `Mixer` stops the trace with a terminal reason; UI says "cannot be traced past a mixer with certainty".
- **Status:** partial

## 26. Should USDT and INR be mixed in one total?
- **Problem:** The graph shows "₹1.42 crore + 1,57,000 USDT" as one number.
- **Why India:** Conversion needs a rate, source and date; presenting a combined figure without them misleads a court.
- **Answer:** Keep totals per asset; show a converted figure only with the declared rate and date; otherwise show "not converted".
- **Code:** `totals` is a per-asset map; UI renders each asset separately; PDF does the same.
- **Status:** solved

## 27. How long do exchanges keep records, and what can I ask for?
- **Problem:** By the time the notice arrives, the exchange may have lost the data.
- **Why India:** PMLA reporting entities must maintain records and verify identity; CERT-In directions require 180 days of logs in India for specified incidents; a s.94 BNSS notice should ask for preservation first, then production.
- **Answer:** Send a preservation request immediately, then a detailed production notice. Ask for KYC, deposit address mapping, trade/P2P records, login IP/device, linked bank account and support chat.
- **Code:** Dispatch offers a "preserve now" text and a "produce records" text; both cite s.94 BNSS and the exact identifiers.
- **Status:** partial

## 28. How do VDA tax rules help (and not prove) a case?
- **Problem:** An officer sees the exchange's tax statement and thinks it proves the crime.
- **Why India:** Income-tax Act s.115BBH taxes VDA gains at 30% without deductions (except cost of acquisition) and no loss set-off; s.194S imposes 1% TDS on VDA transfers (thresholds revised by the Finance Act 2025 — check the current threshold); s.285BAA requires exchanges to report VDA transactions. These prove a taxable transaction and an identity trail, not guilt.
- **Answer:** Use tax/TDS records as corroboration of identity and timing; get the underlying exchange record and bank mapping separately.
- **Code:** Never infer criminal liability from a tax flag; if a tax document is uploaded it is evidence with a hash, and the UI marks it "corroboration only".
- **Status:** open
