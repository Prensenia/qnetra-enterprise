# 6. Privacy and DPDP — victim data, minimisation, retention, breach

The Digital Personal Data Protection Act, 2023 (DPDP Act) applies to digital
personal data processed in India. Police processing for investigation can fall
under the legitimate-use and State exemptions (including s.7 and s.17), but the
principles below are still the right operational default and the courts will ask
about them.

## 71. How much victim data should the helpdesk collect?
- **Problem:** The form asks for Aadhaar, full address and family details "just in case".
- **Why India:** DPDP Act 2023 s.6 requires consent for a specific purpose and s.8 requires the data fiduciary to limit collection to what is necessary. Extra identity data increases breach harm.
- **Answer:** Collect name, mobile, city, bank, UTR/amount and the evidence file. Ask for ID only when a bank/legal process requires it, and say why.
- **Code:** Citizen intake schema has only the required fields; optional fields are marked and not required by the API.
- **Status:** partial

## 72. What consent or notice does the victim get?
- **Problem:** The victim uploads a bank statement with no idea who sees it.
- **Why India:** DPDP s.5 requires a notice of purpose and rights, and s.6 consent must be free, specific, informed and unambiguous. A police investigation may rely on legitimate use/exemption, but a clear notice still builds trust and is good evidence.
- **Answer:** Show a short notice: what is collected, why, who can see it, retention, how to ask for correction, and the grievance contact. Record the notice version accepted.
- **Code:** Helpdesk shows the notice before submit; the case stores `notice_version` and timestamp.
- **Status:** partial (plain-language privacy notice on helpdesk and receipt; no recorded consent)

## 73. Can the data be reused for another purpose?
- **Problem:** A victim's statement is reused for an unrelated awareness poster or a different case.
- **Why India:** DPDP s.6(1) ties consent to the specified purpose; purpose limitation is a core principle. A police case may share data within the investigation and with a court or another agency under law, not for publicity.
- **Answer:** Use data only for the case and lawful sharing; log any cross-case link with the legal basis; no public demo built from real victim data.
- **Code:** Access is case/unit scoped; the public demo uses seeded data; every read of sensitive fields is audited.
- **Status:** partial

## 74. How long should data be kept?
- **Problem:** Old complaints and uploads sit in the system forever.
- **Why India:** DPDP s.8(7) requires erasure once the purpose is served and consent is withdrawn, subject to legal obligations; evidence in a criminal case is under a legal hold. CERT-In directions require 180 days of logs in India.
- **Answer:** Define a retention schedule: case evidence until disposal/appeal and the statutory limitation, then secure deletion; logs at least 180 days and as needed for the audit; delete abandoned uploads.
- **Code:** Retention policy is documented; no route deletes audit rows or evidence during a hold; a disposal routine is a separate approved job.
- **Status:** open

## 75. What must happen on a data breach?
- **Problem:** The database or evidence volume is exposed.
- **Why India:** DPDP s.8(5) requires reasonable security safeguards; s.8(6) requires notice to the Data Protection Board and affected data principals without delay; CERT-In directions (28 April 2022) require reporting of specified cyber incidents within **6 hours** of noticing and 180 days of logs in India; penalties under s.33 and the Schedule can reach ₹250 crore.
- **Answer:** Have a one-page runbook: contain, preserve logs, notify the Board and affected persons, inform CERT-In within 6 hours, rotate keys, review the audit chain.
- **Code:** No silent exceptions; security events are logged; secrets come from environment only; `docs/DEPLOY.md` lists the notification duties.
- **Status:** partial

## 76. Who can read a case?
- **Problem:** Any officer can open any case.
- **Why India:** DPDP minimisation and police unit rules require need-to-know; an auditor is read-only; a citizen sees only their own verified complaint.
- **Answer:** Scope cases to the owning unit, keep an auditor read-only role, verify the citizen's email before showing a complaint, and audit every read.
- **Code:** `access.py` unit scope; `require_staff` / `require_writer`; verified email check for citizens; read actions append audit rows.
- **Status:** solved

## 77. Where must the data be stored?
- **Problem:** The app is hosted outside India or logs leave the country.
- **Why India:** RBI's 2018 payment-data localisation circular requires payment system data to be stored in India; CERT-In directions require covered logs to be stored in India for 180 days; many government tenders require Indian hosting.
- **Answer:** Host the API and database in Mumbai (ap-south-1/bom), keep evidence and logs in India, and name any foreign processor in the notice.
- **Code:** `vercel.json` pins `bom1`; `backend/fly.toml` pins `bom`; the deploy checklist names India-only storage.
- **Status:** solved

## 78. How are API keys and secrets handled?
- **Problem:** A blockchain or model key is stored in the repo or returned to the browser.
- **Why India:** DPDP security safeguards and basic IT hygiene; a leaked key can expose victim data or run up bills. The product runs in police networks and must not ship a shared credential.
- **Answer:** BYOK: the user enters the key, the server encrypts it at rest, responses show only a mask and fingerprint, and model calls are off by default. No key in code, tests, docs or git.
- **Code:** `credentials.py` (Fernet encryption, mask, fingerprint); `byok.py` (never returns the raw key); LLM off unless `LLM_ENABLED` is set; chain adapters are off without a key.
- **Status:** solved (LLM and chain keys)

## 79. What about third-party processors (cloud, bank, exchange, SMS)?
- **Problem:** Victim data flows to a cloud provider, an SMS gateway or an AI vendor.
- **Why India:** Under DPDP s.8, the data fiduciary remains responsible for a processor's acts; the processor must be bound by contract and process only on instructions. Police exemptions do not remove the duty to secure data.
- **Answer:** Keep a processor list, use India-region storage, do not send victim text to an outside model by default, and log any external call.
- **Code:** LLM disabled by default; the citizen helper runs rules locally; on-chain lookups send an address, not a complainant's name.
- **Status:** partial

## 80. What about children's data?
- **Problem:** A school student uploads a complaint and their phone number/photo.
- **Why India:** DPDP s.9 requires verifiable parental consent before processing a child's data and prohibits tracking/behavioural monitoring targeting children; POCSO s.23 protects a child victim's identity.
- **Answer:** Do not knowingly collect a child's data without a guardian route; mask identity in records; never use child data for analytics.
- **Code:** Child-protection flag masks the complainant in UI/PDF; analytics uses case counts only.
- **Status:** open

## 81. How do I handle a correction/erasure request when evidence must stay?
- **Problem:** A complainant says "my name is spelt wrong" or "delete my statement".
- **Why India:** DPDP s.12 gives a right to correction and erasure; the State has obligations to maintain investigation records and evidence cannot be rewritten (write-once rule, s.63 court use).
- **Answer:** Correct a data-entry error by appending a corrected record that references the original (never editing the evidence blob); refuse deletion of evidence under legal hold and explain the basis in writing.
- **Code:** Audit/evidence is append-only; a correction is a new row; the UI explains the legal hold.
- **Status:** partial

## 82. How does a citizen raise a grievance?
- **Problem:** The victim has no contact and no consequence.
- **Why India:** DPDP s.13 requires a grievance redressal mechanism; a citizen also has the 1930 helpline and the unit's public contact.
- **Answer:** Show the unit's grievance contact and the receipt token on the case receipt; give a response time; log the grievance.
- **Code:** Case receipt shows the unit contact; a grievance note can be added to the case and is audited.
- **Status:** partial (DPB grievance route shown in notice; no in-app grievance tracker)

## 83. What about seizing an entire phone?
- **Problem:** The officer takes the victim's or suspect's phone and copies everything.
- **Why India:** Privacy is a fundamental right (K.S. Puttaswamy v Union of India, 2017); BNSS search provisions require recording and reporting (s.105 audio-video, s.185(5) record to Magistrate); data minimisation requires extracting only what the case needs.
- **Answer:** Prefer a targeted extraction (relevant chat, UPI app, bank SMS) with hash of the extraction; record the device and the witness; return the device with a chain-of-custody note.
- **Code:** Evidence metadata captures device/source and extraction scope; no bulk device mirror feature in this product.
- **Status:** partial
