# 5. Jurisdiction and process — who investigates, where, and how long

## 57. Which police station registers the FIR?
- **Problem:** The victim's bank is in Mumbai, the fraudster's account in Delhi, the victim lives in Chandigarh.
- **Why India:** BNSS s.173 allows information about a cognizable offence to be given to the officer in charge of any police station irrespective of the area where the offence was committed (zero FIR), which is then transferred to the competent station. Cyber offences often cross dozens of jurisdictions.
- **Answer:** Register a zero FIR at the convenient station, transfer to the cyber cell with jurisdiction, and record the transfer date.
- **Code:** Case stores `registered_ps`, `unit`, `transfer_history`; intake never refuses a case for "wrong station".
- **Status:** partial

## 58. Cyber cell vs EOW vs local police station?
- **Problem:** The officer does not know which unit owns a UPI-to-USDT case.
- **Why India:** State police rules vary: cyber cells handle cyber/online fraud, EOW handles serious economic offences, and local stations handle the FIR. Inter-state cases often go to the state cyber cell or I4C.
- **Answer:** Check the state's standing order; default to the cyber cell for a tech-heavy trail and EOW for large ponzi/investment frauds; record the owning unit on the case.
- **Code:** Case has `owner_agency`; unit scoping in `access.py` stops another unit reading it.
- **Status:** solved

## 59. What is the ED's role versus the police?
- **Problem:** The money looks laundered; should the case go to the ED?
- **Why India:** PMLA 2002 gives the ED power of search/seizure (s.17), summons (s.50), and provisional attachment (s.5) for scheduled offences; police use BNSS. The ED can act on an FIR/police report as a predicate offence.
- **Answer:** Run the police investigation and send the predicate offence material to the ED where PMLA applies; avoid duplicate attachments on the same asset.
- **Code:** Case can record an ED reference; the audit chain keeps police actions separate from ED orders.
- **Status:** open

## 60. How do I investigate across states?
- **Problem:** A suspect account is in another state and the local branch ignores the phone call.
- **Why India:** A police officer's s.94 BNSS notice can be served on a bank branch or entity in another state, but sensitive requests may need a formal letter through the state police HQ or a court letter of request; I4C/CFCFRMS coordinates cyber complaints.
- **Answer:** Use the statutory written notice with a proper case reference, get it acknowledged, and escalate through the nodal officer or the concerned state cyber cell if refused.
- **Code:** Generated notice has the case id, IO details, legal basis, exact records and a delivery/acknowledgement field.
- **Status:** partial

## 61. What if the server or exchange is outside India?
- **Problem:** The exchange is foreign; the cloud server is in Singapore.
- **Why India:** s.94 BNSS works on a person/entity within India; a foreign entity needs a letter of request / Mutual Legal Assistance Treaty route (the BNSS provisions corresponding to CrPC ss.166A–166B) through the Ministry of Home Affairs/MEA, which can take months.
- **Answer:** Preserve what Indian banks/PSPs hold, request IP/transaction logs from Indian intermediaries, and start the MLAT/letter of request early. Do not expect a foreign exchange to answer an Indian police email.
- **Code:** Foreign targets are flagged `requires_mlat`; the UI does not promise a freeze; the dispatch text separates Indian and foreign steps.
- **Status:** open

## 62. What is a realistic timeline?
- **Problem:** The victim expects money back next week.
- **Why India:** FIR and investigation start quickly, but a final report under BNSS s.193 follows investigation; bank/exchange replies can take days to weeks; courts may take months for attachment and restoration. Cyber cases are often kept pending for the originals/certificates.
- **Answer:** Give staged expectations: complaint/open, preservation request same day, first bank reply days, attachment via Magistrate weeks, chargesheet per BNSS timeline. Do not promise recovery.
- **Code:** Timeline organ shows dated events and next step, not a countdown to a refund.
- **Status:** partial

## 63. What is the NCRP / 1930 / I4C link?
- **Problem:** The citizen already called 1930 and has a 14-digit acknowledgement; the officer starts a new file.
- **Why India:** The National Cybercrime Reporting Portal (NCRP) and the 1930 helpline feed the I4C CFCFRMS system; banks act on CFCFRMS alerts during the golden hour. A duplicate case loses time.
- **Answer:** Capture the NCRP acknowledgement number at intake and link the case; check whether the bank already placed a hold via CFCFRMS before sending a duplicate.
- **Code:** Intake accepts and validates the 14-digit I4C reference; the case shows the linked acknowledgement.
- **Status:** partial

## 64. How do I write to a bank so it acts?
- **Problem:** The bank ignores a vague letter.
- **Why India:** Banks need a legally valid requisition from an authorised officer under s.94 BNSS (CrPC 91) or a court order, with the account number, transaction reference, amount and the legal provision. A nodal officer processes it under the bank's fraud/AML desk.
- **Answer:** Use one standard notice: legal basis, case id, exact account/UTR, the tainted amount, preservation request, requested records, and a contact.
- **Code:** Dispatch generates the notice from stored case rows and only for resolved addressees; no hardcoded bank list.
- **Status:** solved

## 65. How do I get telecom/CDR and IP logs?
- **Problem:** The officer needs the IP behind a login or the phone linked to an account.
- **Why India:** s.94 BNSS to the ISP/telecom operator; KYC records; TSPs and ISPs keep specified logs (CERT-In directions require 180 days for logs in India for the entities covered; telecom licences have their own retention rules). IP logs may be NAT-shared, so a single IP is not a person.
- **Answer:** Ask for the IP with timestamp and port plus subscriber mapping; treat NAT logs as a lead; get device/KYC separately.
- **Code:** Case stores IP/analyst notes with source and time; the PDF prints the source and "not an identification by itself".
- **Status:** partial

## 66. Does the account holder get a show-cause before attachment?
- **Problem:** The account is frozen without hearing the holder.
- **Why India:** BNSS s.107(2) requires a notice giving 14 days to show cause before attachment; s.107(5) permits an ex-parte interim order only where notice would defeat the object. A notice must also go to a person holding property on the suspect's behalf (s.107(3)).
- **Answer:** Follow the show-cause route by default; record why an ex-parte interim order was necessary; serve the actual holder, not just the branch.
- **Code:** Notice generator has a show-cause version and an interim-order version, each citing the sub-section; the case logs service.
- **Status:** partial

## 67. What about bail and return of seized devices?
- **Problem:** The accused seeks bail; the complainant wants the phone back.
- **Why India:** PMLA offences have a stricter bail test (s.45 PMLA, Vijay Madanlal Choudhary v Union of India, 2022); seized devices may be returned under the BNSS property-disposal provisions with conditions; evidence must be preserved by hash and copy before return.
- **Answer:** Hash and copy the device data before release; seek conditions (no destruction, produce on demand); keep the audit record.
- **Code:** Device/evidence rows are write-once; a release event is appended, never a delete.
- **Status:** open

## 68. What changes when the victim or suspect is a child?
- **Problem:** A child is a victim of online sexual extortion or a juvenile is a mule account holder.
- **Why India:** POCSO s.19 requires every person to report a sexual offence against a child, s.21 punishes failure to report, and s.23 restricts disclosure of the child's identity; IT Act s.67B covers child sexual abuse material; juvenile justice law applies to a child in conflict with law. BNSS s.193(2) sets a two-month target for POCSO investigations.
- **Answer:** Escalate immediately, preserve CSAM without recirculating it, restrict access to the case, and never show the child's identity in the UI or PDF.
- **Code:** Case has a `child_protection` flag that restricts export and masks complainant identity; access is unit-scoped.
- **Status:** open

## 69. What about a foreign crypto exchange that serves Indian users?
- **Problem:** The exchange is registered offshore but has Indian customers.
- **Why India:** A VASP serving Indian users may be a reporting entity under PMLA and subject to FIU-IND; still, enforcement against a foreign entity needs the MLAT/letter-of-request route or action through its Indian subsidiary/nodal officer.
- **Answer:** Identify whether it has an Indian entity; serve that entity under s.94 BNSS; otherwise start the foreign request and tell the victim honestly.
- **Code:** VASP directory records jurisdiction and Indian presence separately; the notice generator does not address a foreign entity as if it were an Indian bank.
- **Status:** partial

## 70. When should a small cyber cell escalate?
- **Problem:** The case outgrows the local cell's tools or jurisdiction.
- **Why India:** CERT-In (under IT Act s.70B) handles incident response and coordination, I4C coordinates cybercrime, state cyber cells handle inter-district cases, and the ED/CBI have specific domains. Early escalation preserves evidence.
- **Answer:** Escalate when there is a foreign target, a critical infrastructure incident, a series of linked cases, or a need for a specialised forensic lab; preserve logs first.
- **Code:** Case has an escalation note and owner history; every escalation is audited.
- **Status:** open
