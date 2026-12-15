# 4. Evidence and court — hash, custody, audit trail, s.63(4) certificate

## 43. What does "hash at seizure" mean in practice?
- **Problem:** The officer seizes a phone or a CSV and hashes it a week later.
- **Why India:** BSA 2023 s.63(4) and the Schedule require the hash value and algorithm of the electronic record; a digest taken late cannot show the file was unchanged at seizure. The panchnama / seizure memo must record the hash at the time of seizure.
- **Answer:** Compute SHA-256 of the bytes at first write or seizure, record it in the panchnama with tool/version and time (IST, with UTC stored), and write the blob once.
- **Code:** Upload handler hashes the bytes server-side, compares with the client digest, stores the blob at `EVIDENCE_DIR/<sha256>` and writes an audit row.
- **Status:** solved

## 44. How do I prove chain of custody?
- **Problem:** The file moved from the phone to a laptop to a pen drive to the cyber cell.
- **Why India:** The court asks who handled the record and whether it could have changed; BSA s.63 conditions assume proper operation and lawful control. A gap in custody is a standard defence attack.
- **Answer:** Log each transfer: from, to, date/time, digest, purpose, acknowledgement. Keep the original sealed where possible; work from a verified copy.
- **Code:** `evidence_files` row has uploader and time; the audit chain appends every action with actor, role and IP; the PDF lists custody rows.
- **Status:** partial

## 45. How do I prove the audit trail itself was not edited?
- **Problem:** An officer with DB access could update an audit row.
- **Why India:** The defence will challenge any software-generated log. A plain digest chain can be recomputed by anyone with DB access unless it is keyed and anchored.
- **Answer:** Use HMAC-SHA256 with a server-held key over every stored field, chain each row to the previous, and keep a separate anchor table. Recompute at verification; never silently repair.
- **Code:** `backend/app/audit.py` (`audit_hmac`, `verify_chain`, `chain_order`), `backend/app/db.py` (`append_audit_row`, `ChainAnchor`); add a verify endpoint.
- **Status:** partial (verify endpoint is Wave D)

## 46. What does the BSA s.63(4) certificate need?
- **Problem:** A PDF printout of bank rows is filed without a proper certificate.
- **Why India:** BSA 2023 s.63(4) requires a certificate in the Schedule at each submission, identifying the record, the manner of production, the device details and the s.63(2) conditions; the Schedule also requires the hash value and algorithm with a hash report. Arjun Panditrao Khotkar v Kailash Kushanrao Gorantyal (2020) made the certificate mandatory.
- **Answer:** Produce the Schedule-style certificate with Part A (party/person in charge) and Part B (expert), attach the hash report, and file it with every electronic exhibit.
- **Code:** `backend/app/routers/reporting.py` builds the dossier from stored rows; track the Schedule fields in the PDF.
- **Status:** partial

## 47. Who signs Part A and Part B?
- **Problem:** The certificate has a blank signature line and nobody knows whose name goes there.
- **Why India:** Under the BSA Schedule, Part A is filled by the party / person in charge of the device or record source, and Part B by an expert. A police officer signing as "expert" without qualification is a weak certificate; a blank DSC line reads as unsigned.
- **Answer:** Part A: the IO or the record custodian who produced the record. Part B: the notified/qualified digital forensics examiner who performed the hash and acquisition. Both sign and date in IST; state that a printed copy is signed by hand if no DSC is used.
- **Code:** PDF names the IO and examiner as fields and states "DSC not applied; signed by hand on the printed copy"; no blank signature line.
- **Status:** solved

## 48. What about records produced before 1 July 2024 (IT Act s.65B)?
- **Problem:** Old bank records were collected under the CrPC/Evidence Act era.
- **Why India:** IT Act 2000 s.65B(4) required a certificate signed by a person occupying a responsible position; Anvar P.V. v P.K. Basheer (2014) and Arjun Panditrao (2020) made it mandatory. BSA s.63 applies from 1 July 2024; s.65B still governs earlier records and pending proceedings under the saving rules.
- **Answer:** For pre-transition records, keep the s.65B certificate in the file; for new records use the BSA Schedule certificate. Do not mix the two forms in one exhibit.
- **Code:** Evidence metadata has `certificate_scheme: "65B" | "63_BSA"` and the dossier prints the scheme of each exhibit.
- **Status:** partial

## 49. How does an expert depose on a hash and a trace?
- **Problem:** The examiner is asked "how do you know this wallet is the accused's?" and freezes.
- **Why India:** The expert can speak to methodology and the integrity of the hash (expert opinion under the BSA); ownership and guilt come from other evidence (KYC, bank records, admissions). An expert who overclaims is discredited.
- **Answer:** Prepare a one-page method note: tools, algorithm, inputs, steps, limits. State clearly what the software did not verify.
- **Code:** The dossier lists the hash algorithm, the verification steps and a "not verified" section; `docs/TAINT.md` documents the arithmetic.
- **Status:** partial

## 50. What will a defence lawyer attack?
- **Problem:** The officer does not know the weak points before filing.
- **Why India:** Common attacks: missing s.65B/s.63 certificate, hash mismatch, file edited after capture, timezone confusion, a spreadsheet typed by hand, a caller-supplied graph snapshot, missing panchnama witness, or a DB row changed after the export.
- **Answer:** Close each hole with a record: certificate at each submission, hash at capture, UTC storage, server-built PDF from stored rows, audit chain verification, and a stated list of what was not verified.
- **Code:** Every export re-hashes the blob, verifies the audit chain, and prints what was and was not verified; tampering returns 409 and no PDF.
- **Status:** partial (Wave D expands the "not verified" text)

## 51. How do I authenticate a bank statement?
- **Problem:** A PDF/CSV from a victim or a WhatsApp screenshot is filed as a bank record.
- **Why India:** Bankers' Books Evidence Act 1891 s.2(8) allows a certified copy of a banker's book; BNSS s.94 can require the bank to produce a certified statement and certificate. A screenshot is only a lead.
- **Answer:** Treat the victim's file as a lead, then obtain the bank's certified statement under s.94; hash both and link them.
- **Code:** Evidence row stores `source_type` (citizen upload, bank production, exchange production); the PDF distinguishes them.
- **Status:** partial

## 52. Is a printed copy enough for an electronic record?
- **Problem:** The court asks for the "original".
- **Why India:** BSA s.63 permits a copy/printout of an electronic record when the conditions and certificate are met; the device/record-source particulars are part of the form.
- **Answer:** Keep the original file and hash; file the printout or PDF with the certificate and device particulars; be ready to produce the original.
- **Code:** Evidence blob is retained write-once and never discarded; the PDF includes file name, size, hash and upload time.
- **Status:** solved

## 53. How do I handle timezone and clock differences?
- **Problem:** The statement says 10:31, the exchange says 04:31 UTC, the chain says 05:01.
- **Why India:** Indian official times are IST (UTC+5:30), but servers log UTC; CERT-In directions require NTP synchronisation to NIC/NPL servers. A 5:30 error can make an impossible sequence look possible.
- **Answer:** Store UTC everywhere; display IST with the zone written next to it; record the source clock and any skew; never silently convert.
- **Code:** `utc_now()` stores UTC; UI labels IST; timeline keeps original string and parsed UTC.
- **Status:** solved

## 54. Which hash algorithm is acceptable?
- **Problem:** An old tool outputs MD5 or SHA-1.
- **Why India:** The BSA Schedule lists SHA-256 among acceptable algorithms; MD5/SHA-1 are collision-broken and weaken the certificate. The hash report must name the algorithm.
- **Answer:** Use SHA-256 (FIPS 180-4). Record the algorithm name and tool version; re-hash old records with SHA-256 at intake and keep the old digest as metadata.
- **Code:** `hashlib.sha256` throughout; the PDF prints the algorithm and "valid 64-hex" check; reject a non-64-hex digest as INVALID.
- **Status:** solved

## 55. What about evidence retention and deletion requests?
- **Problem:** A data subject asks to delete personal data while the case is pending.
- **Why India:** DPDP Act 2023 gives a right to erasure (s.12) but the data fiduciary may retain for legal obligations and legal proceedings; evidence in a criminal case is under a legal hold, and destroying it can be an offence.
- **Answer:** Refuse deletion of case evidence and audit rows during the legal hold; explain the legal basis; delete unrelated personal data when the purpose ends.
- **Code:** No delete route exists for evidence or audit rows; retention is documented and the case can be sealed after disposal.
- **Status:** partial

## 56. Why does every output carry the disclaimer?
- **Problem:** An officer or a citizen treats a score or graph as a finding of guilt.
- **Why India:** An investigating officer must independently verify under BNSS s.94 and the presumption of innocence applies; a product that asserts guilt creates prejudice and is a defence target.
- **Answer:** Put the exact line on every officer output: "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023." Include it in the PDF and on screen.
- **Code:** `DISCLAIMER` in `reporting.py`; same text in UI cards; tests assert the PDF contains it.
- **Status:** solved
