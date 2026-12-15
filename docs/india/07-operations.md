# 7. Operations — CERT-In, logs, staffing, cost, what a small cell can run

## 84. What is the 6-hour CERT-In reporting duty?
- **Problem:** A breach or ransomware incident happens at the cyber cell and nobody knows the deadline.
- **Why India:** CERT-In's Directions of 28 April 2022 under IT Act s.70B(6) require specified cyber security incidents to be reported to CERT-In within **6 hours** of noticing; the directions list the incident types and the reporting format.
- **Answer:** Report within 6 hours, preserve logs first, and record the acknowledgement. This is separate from a DPDP breach notice to the Data Protection Board.
- **Code:** Deploy/ops runbook lists the CERT-In duty and contact; the audit log records security events with UTC time so the 6-hour clock is provable.
- **Status:** open

## 85. How long must logs be kept, and where?
- **Problem:** The log server rotates logs after 7 days.
- **Why India:** CERT-In's 2022 directions require covered entities to maintain logs for **180 days** within India and sync clocks to NTP servers of NIC/NPL. A short retention breaks both incident response and court proof.
- **Answer:** Retain security and access logs and the audit chain for at least 180 days (longer for a case under legal hold), in India, with NTP-synced clocks.
- **Code:** Audit rows are never deleted; deploy config stores the DB and evidence volume in Mumbai; document the 180-day retention in `docs/DEPLOY.md`.
- **Status:** partial

## 86. What staffing does the product assume?
- **Problem:** One constable is expected to be the IO, the forensic examiner and the administrator.
- **Why India:** BSA s.63(4) needs Part A (party/custodian) and Part B (expert) from different roles; separation of duties is a control against evidence tampering; an auditor must be read-only.
- **Answer:** Define at least four roles: investigating officer, forensic examiner, unit administrator, read-only auditor. A small cell can share people only with a recorded conflict check.
- **Code:** Roles in `auth.py`; auditor read-only; admin keys; exporter must be a writer; audit rows carry actor and role.
- **Status:** solved

## 87. What is the cost per case for a small cell?
- **Problem:** The cell has no budget for per-seat AI or expensive SaaS.
- **Why India:** Cyber cells in district police are under-resourced; procurement needs a per-case estimate and data-localisation compliance. A per-token LLM bill in USD is hard to approve.
- **Answer:** Offer a zero-key mode: deterministic matching, local parsing, no model calls. BYOK lets the cell bring its own key if it has one. Host on a small India-region Postgres + one API instance.
- **Code:** LLM off by default; correlation is deterministic; on-chain adapters are off without a key; CSV parsing and hashing run locally.
- **Status:** partial

## 88. What can a small cyber cell actually run?
- **Problem:** The product assumes Neo4j, Docker, a GPU and 24x7 staff.
- **Why India:** Many district cells have one or two laptops and intermittent power/network.
- **Answer:** Run without Neo4j (optional), without an LLM, with a single FastAPI process and Postgres; the browser helper works offline; export is a single PDF.
- **Code:** Neo4j optional (`USE_NEO4J` false); graph reads from the case document; `docker compose` binds DB to loopback; the frontend has a clear error state when the API is down.
- **Status:** solved

## 89. How do I avoid vendor lock-in?
- **Problem:** The cell cannot export its cases if the vendor disappears.
- **Why India:** Government procurement favours open standards and exit rights; evidence belongs to the police, not the software company.
- **Answer:** Provide JSON/CSV export of case data and the PDF dossier; keep the hash format standard SHA-256; allow removing any BYOK key.
- **Code:** API returns case graph as JSON; evidence blobs are plain bytes named by digest; BYOK delete route removes the key.
- **Status:** partial

## 90. How do I back up and restore?
- **Problem:** The server disk dies and the audit chain/evidence is lost.
- **Why India:** The audit chain and evidence are the case; losing them can destroy a prosecution and violates custody. A backup is also personal data and needs protection.
- **Answer:** Back up Postgres and the evidence volume together, encrypted, with a tested restore; record the backup hash; test restore quarterly.
- **Code:** `scripts/backup.sh` and `scripts/restore.sh` exist; runbook documents the test.
- **Status:** partial

## 91. What if Q-Netra itself is compromised?
- **Problem:** An attacker edits audit rows or replaces an evidence blob.
- **Why India:** A compromised evidence system poisons every case; CERT-In reporting and DPDP breach duties apply; the court needs to know which exports are trustworthy.
- **Answer:** Detect via verify-chain and blob re-hash; preserve the compromised DB for forensics; rotate the audit HMAC key and encryption key; notify per law; mark affected exports.
- **Code:** Export refuses on a hash mismatch or chain failure; a verify-chain endpoint reports the first bad row; secrets are environment-only.
- **Status:** partial (verify-chain endpoint and anchor check shipped; no tested incident runbook)

## 92. How do I stop misuse by staff?
- **Problem:** An officer exports every case or reads a celebrity's complaint.
- **Why India:** Need-to-know access, DPDP purpose limitation and departmental discipline; unauthorised access to data is a disciplinary and potentially criminal matter.
- **Answer:** Unit scoping, role checks, audit every read/export, rate limits, and no bulk export button. Supervisor reviews unusual access.
- **Code:** `access.py`, `require_staff`/`require_writer`, `add_audit` on reads and exports, intake rate limits.
- **Status:** partial

## 93. What turnaround should the product aim for?
- **Problem:** The pitch says "30 minutes" but the process takes days.
- **Why India:** The first hours matter for a bank hold during the golden hour; FIR and bank notices can move quickly; court processes take longer.
- **Answer:** Target: complaint filed in minutes; hash and preserve on upload; first s.94 notice ready in the same session; do not promise a freeze or refund.
- **Code:** The UI tracks time since incident and action timestamps; it reports the actual state, not a guaranteed countdown to recovery.
- **Status:** partial

## 94. How do I work with banks and exchanges day to day?
- **Problem:** The officer has no contact or template and emails a generic address.
- **Why India:** Each bank has a nodal officer/fraud desk and each VASP has a compliance desk; the RBI/SEBI/I4C ecosystem expects a proper legal requisition, not an informal call.
- **Answer:** Keep a directory with source/date, use the standard s.94 notice, record acknowledgement and follow-up.
- **Code:** VASP directory and bank helpdesk list store source and disclaimer; dispatch uses only case-derived addressees.
- **Status:** partial

## 95. What if CSV/OCR data is wrong?
- **Problem:** A bank CSV has a preamble, merged cells, or the OCR misreads a digit.
- **Why India:** Bank exports vary by bank and version; a wrong amount or UTR destroys the case and misleads the court.
- **Answer:** Reject rows that fail validation, show the rejected count, keep the original file hash, and never silently drop rows.
- **Code:** CSV normaliser validates UTR/amount/timestamp per row; rejects are shown; evidence stores the original bytes and digest.
- **Status:** partial

## 96. How does the product keep up with the law?
- **Problem:** The law changes (BNSS/BSA/PMLA/tax/DPDP) and the UI cites a stale section.
- **Why India:** The new criminal laws took effect 1 July 2024; BNSS/BSA replaced CrPC/Evidence Act; tax thresholds change with Finance Acts; DPDP rules are phased. Stale citations weaken the certificate.
- **Answer:** Keep a dated legal reference file, review quarterly with counsel, and version the wording used in notices and PDFs.
- **Code:** `docs/india/` is versioned; the PDF prints the generated time and the statutory route; a legal review checkbox is required before filing.
- **Status:** partial
