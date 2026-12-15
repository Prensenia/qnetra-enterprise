# 1. Money flow — UTR, mule accounts, layering, cash-out, taint

## 1. Which reference proves two bank rows are the same payment?
- **Problem:** A statement gives a UTR; another bank gives a reference. Are they the same transfer?
- **Why India:** UPI uses a 12-digit RRN, IMPS uses a UTR, NEFT uses a 16-character UTR, RTGS uses a UTR, and each bank may print it differently. A UTR is only unique within its rail and cycle.
- **Answer:** Match on rail + UTR + amount + timestamp + bank, not on one string. Keep the original row and its source line.
- **Code:** Store `utr`, `rail`, `bank`, `source_locator`, `evidence_id` per row; never collapse two rows into one without a recorded match reason.
- **Status:** partial

## 2. Is a bank statement row evidence or a claim?
- **Problem:** A CSV pasted by a citizen or officer is treated as a confirmed transaction.
- **Why India:** BSA 2023 s.63 requires the electronic record and a Schedule certificate; a bank's certified statement is a copy admissible under the Bankers' Books Evidence Act 1891 s.2(8). An unverified paste is neither.
- **Answer:** Label every imported row `alleged` until a stored exhibit and a production/certified copy back it. Keep provenance fields.
- **Code:** `verification_status` stays `alleged` unless `evidence_reference` names a stored exhibit; the PDF prints the status.
- **Status:** solved

## 3. When is an account a mule account?
- **Problem:** One suspicious credit makes the UI call an account a "mule".
- **Why India:** RBI's KYC Master Directions and the RBI MuleHunter.AI initiative treat mule accounts as an informed suspicion, not a conviction. Calling an innocent student's account a mule exposes the officer to defamation and a departmental complaint.
- **Answer:** Use factor-based suspicion: rapid in-out, many victims, shared device/IP/UPI handle, withdrawal pattern. Say "suspected mule" and list the factors.
- **Code:** Risk reasons are an explicit list with points; never emit a bare "MULE" label without reasons and the legal disclaimer.
- **Status:** partial

## 4. How many hops should a trace follow?
- **Problem:** A trace can run forever across accounts and wallets, and every hop needs its own record.
- **Why India:** Each bank hop needs a fresh s.94 BNSS production request or a certified statement; an unproved hop is hearsay for the next bank's record.
- **Answer:** Set an explicit hop limit, stop when value reaches zero or mixes into an unproved account, and mark each hop with its exhibit.
- **Code:** `trace_taint(..., hop_limit=6)` records depth, path and `evidence_id` per edge; held value at the limit is reported as a terminal.
- **Status:** solved

## 5. How do I detect cash-out?
- **Problem:** Money disappears from the bank trail and the officer does not know where.
- **Why India:** Cash withdrawal at ATM, POS, or transfer to a merchant is common in mule chains; ATM CCTV and switch logs are separate records from the bank statement and are often not preserved beyond a short window.
- **Answer:** Look for withdrawal within minutes/hours of a credit, at an ATM near the account holder's address, or repeated just-under-reporting amounts. Issue an early preservation request for CCTV and ATM switch logs.
- **Code:** Flag in-out velocity in risk reasons; never infer cash-out without the withdrawal row; keep timestamps UTC and display IST.
- **Status:** partial

## 6. What is the taint/dilution formula and why this one?
- **Problem:** Officers and judges need one arithmetic rule for how much of a mixed balance is "proceeds of crime".
- **Why India:** BNSS s.107(4) allows attachment only of property found to be proceeds of crime; PMLA s.24 shifts the burden once the predicate offence and proceeds are shown, but the investigator must still give a defensible nexus.
- **Answer:** Pro-rata dilution per hop: `new_ratio = (received × prior_ratio) / (pre_balance + received)`. It conserves the original taint and never invents more than was received. Document that FIFO could give a different answer; this is a policy choice, not a universal truth.
- **Code:** `backend/app/onchain.py` (`trace_taint`) and `backend/app/graph_store.py` (`dilution`); formula in module docstring and in `docs/TAINT.md`.
- **Status:** solved

## 7. How much of a downstream account can I freeze?
- **Problem:** A ₹50,000 tainted credit lands in an account holding ₹10 lakh salary savings; the bank freezes all ₹10 lakh.
- **Why India:** BNSS s.107(1) requires an application to the Magistrate with SP/Commissioner approval, s.107(2) gives a 14-day show-cause, and s.107(4) limits attachment to what is found to be proceeds of crime. Sweeping innocent funds invites writ petitions and s.107 restoration.
- **Answer:** Freeze only the tainted proportion or an identified tainted amount; request a lien for that figure; give the bank the calculation and the exhibit list.
- **Code:** Dilution output gives ratio and tainted value; freeze notice must show the formula and the cap; UI warns when a full-account freeze is typed.
- **Status:** partial

## 8. What about round-tripping through sister accounts?
- **Problem:** The same person moves money through family and shell accounts to break the trail.
- **Why India:** PAN is the common bank KYC identifier, but sharing it needs a legal request to the bank (s.94 BNSS) or FIU-IND information sharing. Name matching alone gives false positives (common names, transliteration).
- **Answer:** Ask the bank for PAN-linked and device/IP-linked accounts; treat a match as a lead until KYC is produced.
- **Code:** Store `pan_hash` only if obtained legally and masked; never auto-merge accounts on name similarity; log every correlation run.
- **Status:** open

## 9. How do I spot structuring and velocity?
- **Problem:** Transfers split just below thresholds or blasted out in minutes.
- **Why India:** Cash transactions face reporting thresholds under the Income-tax Act (e.g. s.269ST limits cash receipts) and PMLA reporting entities file CTR/STR; UPI has no cash threshold, so velocity and fan-out are stronger signals.
- **Answer:** Report counts and timing per minute/hour; use bank STR/CTR reports as independent corroboration; do not assume a legal threshold applies to UPI.
- **Code:** Risk rules store the rule, threshold, window and score; the screen says "rule", not "offence".
- **Status:** partial

## 10. Should I freeze the victim's account?
- **Problem:** A panicked victim's own account sometimes gets swept into a lien.
- **Why India:** The victim's debit is the origin; freezing it blocks salary and causes further harm. The golden-hour action is to ask the beneficiary bank to hold the credit, not to freeze the victim.
- **Answer:** Never attach the victim's account; mark the victim node protected; send the hold request to the first beneficiary bank and the exchange nodal desk.
- **Code:** Access/attachment guard rejects a freeze target flagged `Victim`; notice generator emits the beneficiary bank only.
- **Status:** partial

## 11. How does the victim get money back?
- **Problem:** The victim is told "we will recover it" and waits forever.
- **Why India:** BNSS s.107(6) lets the Magistrate direct the District Magistrate to distribute proceeds of crime rateably to affected persons; PMLA has its own restitution route; bank chargeback is not guaranteed. CM relief funds and victim compensation schemes are separate.
- **Answer:** Tell the victim the actual stage: hold, attachment, trial, restitution. Never promise a refund date. Track claim amount per victim for rateable distribution.
- **Code:** Citizen status text lists stages without promising money; case stores per-victim claims; PDF does not say "refund ordered".
- **Status:** partial

## 12. What if many victims paid into one account?
- **Problem:** Ten victims' money mixed in one mule account; each asks for a full freeze.
- **Why India:** s.107(6) BNSS requires rateable distribution; double counting the same balance across victims inflates the freeze and harms the account holder's creditors.
- **Answer:** Aggregate claims by victim, cap total attachment at the proven tainted amount, and record each victim's share.
- **Code:** Case data holds a `victims` list with claim amounts; dilution caps at the tainted figure; PDF prints the aggregate once.
- **Status:** open

## 13. Who is liable for a cash withdrawal from a mule account?
- **Problem:** The account holder says "I lent my account"; the withdrawer says "I did not know".
- **Why India:** Liability turns on knowledge and role under BNS 2023 cheating (s.318) and criminal breach of trust (s.316), or abetment; the account holder's statement under PMLA s.50 (if ED) or BNSS s.180 (police) is not a confession. ATM CCTV and withdrawal slips need preservation.
- **Answer:** Prove who withdrew with CCTV, device, and bank switch records; do not rely on a s.50 statement alone.
- **Code:** Keep each statement as a document with hash and date; UI labels statements "recorded", not "proved".
- **Status:** open

## 14. What about cross-border fiat transfers?
- **Problem:** Money leaves India by SWIFT or a correspondent bank.
- **Why India:** FEMA 1999 governs foreign exchange and RBI's payment data localisation circular (2018) keeps payment records in India; a foreign bank is outside s.94 BNSS, so a letter of request / MLAT route is needed.
- **Answer:** Stop at the Indian leg, preserve the SWIFT message (s.94 to the Indian bank), and flag the foreign leg as requiring MLAT. Do not display it as a confirmed domestic hop.
- **Code:** Edge has `jurisdiction: domestic|foreign|unknown`; foreign edges show the MLAT note; no auto-taint across an unproved foreign hop.
- **Status:** open
