# India Field Questions — Q-Netra Overhaul

This folder is the specification for the overhaul. It lists **110 numbered
questions, dilemmas and problems** that an Indian investigating officer, a bank
fraud desk or a court will actually meet. Each item has five parts:

- **(a) Problem** — the question in one line.
- **(b) Why India** — why it matters here, with the statute or rule named.
- **(c) Answer** — the practical approach.
- **(d) Code** — what the product must do about it.
- **(e) Status** — `solved`, `partial` or `open` at the time of writing.

## Groups

| file | items | area |
|---|---|---|
| [01-money-flow.md](01-money-flow.md) | 1–14 | UTR, mule accounts, layering, cash-out, taint |
| [02-p2p-crypto.md](02-p2p-crypto.md) | 15–28 | P2P, exchange deposit, on-chain correlation, VDA tax |
| [03-wallets-blocking.md](03-wallets-blocking.md) | 29–42 | freeze, attachment, false positives, sanctions |
| [04-evidence-court.md](04-evidence-court.md) | 43–56 | hash, custody, audit chain, s.63(4) BSA, defence |
| [05-jurisdiction-process.md](05-jurisdiction-process.md) | 57–70 | cyber cell, EOW, ED, inter-state, MLAT, timelines |
| [06-privacy-dpdp.md](06-privacy-dpdp.md) | 71–83 | DPDP Act 2023, minimisation, retention, breach |
| [07-operations.md](07-operations.md) | 84–96 | CERT-In, logs, staffing, cost, backups |
| [08-product.md](08-product.md) | 97–110 | officer view, citizen view, language, a11y, audit |

## How to read the law here

The legal position is written as of December 2026 for Indian law. It is
engineering guidance, not legal advice; counsel must review the final wording
before a court filing.

Two section numbers in the task brief need correction, so the rest of the
document uses the verified BNSS 2023 numbers:

- **BNSS s.94** is the summons/order to produce a document or electronic
  communication (the old CrPC s.91). It is the base power for a bank or exchange
  production request.
- **BNSS s.105** is audio-video recording of a search and seizure.
- **BNSS s.106** is the police power to seize property, and **s.106(2)–(3)**
  require the seizure to be reported forthwith to the officer in charge and to
  the Magistrate.
- **BNSS s.107** is attachment, forfeiture **or restoration** of property. The
  Investigating Officer applies to the Magistrate under s.107(1) with the
  approval of the Superintendent or Commissioner of Police; the Magistrate gives
  a 14-day show-cause under s.107(2), may pass an interim ex-parte order under
  s.107(5), orders attachment under s.107(4), and directs rateable distribution
  to victims under s.107(6).
- **BNSS s.168** is "Police to prevent cognizable offences", not a report to a
  Magistrate. The "report of investigation by a subordinate police officer" is
  **BNSS s.188**, and the final report (charge-sheet) is **BNSS s.193**.
- **BNSS s.173** is the FIR / information in a cognizable case; **BNSS s.185**
  is search by a police officer, with the search record sent to the Magistrate
  within 48 hours under s.185(5).
- **BSA 2023 s.63(4)** requires a certificate in the **Schedule** at each
  submission: **Part A** by the party / person in charge of the device and
  **Part B** by an expert, each with the hash value and algorithm and an
  enclosed hash report. It replaces the old **IT Act 2000 s.65B(4)** route for
  records submitted after 1 July 2024; s.65B still governs older records and the
  case law (Anvar P.V., Arjun Panditrao Khotkar) still explains the strictness.

## Status at the start of the overhaul

Most rows start as `partial` or `open`. The demo already has a server-side
hash chain, write-once evidence blobs, a Section 63(4) PDF and a proportional
dilution calculator. It does not have a P2P correlation engine, hardened
blockchain adapters, a verify-chain endpoint, or the P2P result display.
