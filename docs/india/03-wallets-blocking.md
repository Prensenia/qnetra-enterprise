# 3. Wallets and blocking — freeze without hitting innocent wallets

## 29. How do I freeze a bank account without freezing innocent salary?
- **Problem:** A tainted credit lands in a salary account; a full freeze blocks rent and food.
- **Why India:** BNSS s.107(1) requires an application to the Magistrate with SP/Commissioner approval; s.107(2) gives a show-cause; s.107(4) attaches only property found to be proceeds of crime. A bank can place a lien only for the disputed amount if the request says so.
- **Answer:** Request a lien for the tainted amount or proportion, not the whole balance; name the credit being challenged; ask the bank to keep the remaining funds usable.
- **Code:** Freeze notice computes the cap from dilution; warns on a full-balance figure; stores the cap and the exhibit in the audit row.
- **Status:** partial

## 30. What is the route to freeze an exchange account or VASP deposit?
- **Problem:** The officer wants an exchange to freeze a user's crypto.
- **Why India:** Police can issue a s.94 BNSS production notice to the exchange's Indian compliance/nodal officer; the exchange is an FIU-IND reporting entity under PMLA. The ED can provisionally attach proceeds under PMLA s.5 or search under s.17. A police officer does not directly "freeze" a private company's ledger without legal process.
- **Answer:** Send a written s.94 notice to the exchange nodal officer asking to preserve records and place a hold on the named account/wallet; copy the case details; escalate to FIU-IND/ED where PMLA applies.
- **Code:** Dispatch builds the notice from the case's exchange nodes, with the exact address, tx hashes and the s.94 basis; no automatic action.
- **Status:** partial

## 31. Can a private (self-custody) wallet be blocked?
- **Problem:** The suspect holds a hardware/metamask wallet. Can the police freeze it?
- **Why India:** No Indian statute lets a police officer freeze a self-custody private key; only the holder or a court-ordered transfer/access can do that, and exchanges can be told not to accept deposits from the address. Sanctions screening can flag it.
- **Answer:** Say plainly: a self-custody wallet cannot be frozen by the product or the police. The practical steps are exchange deposit blocks, a court order, and preserving the address in the case.
- **Code:** UI and notice state "self-custody: no freeze available"; the address is labelled and never shown with a fake freeze button.
- **Status:** open

## 32. What does a false positive cost?
- **Problem:** Freezing an innocent P2P seller or an exchange hot wallet causes complaints, writ petitions and compensation claims.
- **Why India:** Natural justice requires a show-cause (s.107(2) BNSS); a wrongful freeze can be challenged in writ jurisdiction; DPDP Act 2023 security and accuracy duties apply to personal data; reputational and compensate costs fall on the unit.
- **Answer:** Rank action by evidence: preserve first, ask questions, then attach with a show-cause unless s.107(5) ex-parte conditions genuinely apply. Record the reason for any ex-parte order.
- **Code:** Attachment target requires a `basis` and a `confidence` field; UI blocks submission without them; every run is audited.
- **Status:** open

## 33. How does sanctions screening work?
- **Problem:** An address may be on a sanctions list, and the officer needs a defensible check.
- **Why India:** India implements UN Security Council sanctions (UNSC consolidated list, published by the Ministry of External Affairs / MeitY under the relevant orders); foreign lists such as OFAC are used by exchanges but are not Indian law by themselves.
- **Answer:** Screen against the UN list and record the list source, date and exact match; treat an OFAC-only match as a risk flag, not an Indian seizure order.
- **Code:** Address screening result stores `list_source`, `listed_at`, `matched_at`; no list is bundled as a hardcoded truth without a date.
- **Status:** open

## 34. How do I attribute a wallet to a person?
- **Problem:** The officer sees an address and wants to name the owner.
- **Why India:** On-chain data has no name; attribution comes from exchange KYC, a court order, or a public claim. A single hop or a name on a block explorer is not identity.
- **Answer:** Attribute only with a source (exchange KYC, court record, signed statement). If the source is an inference, label it "possible attribution".
- **Code:** Node metadata carries `attribution_source` and `confidence`; the UI shows the source or "unknown".
- **Status:** partial

## 35. How do I treat an exchange hot wallet?
- **Problem:** The graph shows a high-volume address; is it the mule?
- **Why India:** Hot wallets pool customer funds; freezing them disrupts thousands of innocent users and is a regulatory incident for the exchange.
- **Answer:** Tag it as an exchange wallet, not a suspect wallet. Ask the exchange for the user-level record behind the transfer.
- **Code:** Exchange-tagged nodes get a distinct type and colour; attachment refuses an exchange-tagged node and explains why.
- **Status:** partial

## 36. How is a wrongly frozen amount restored?
- **Problem:** A court or bank realises the hold swept innocent money.
- **Why India:** BNSS s.107 covers restoration of property as well as attachment and forfeiture; the Magistrate can order release; PMLA has its own restoration route; the bank's grievance process can lift a lien on a court order.
- **Answer:** Keep a restoration application template citing s.107 BNSS; record every partial release; do not require the victim to file a separate civil suit for a simple excess lien.
- **Code:** Case stores attachment and release events; the restoration packet is generated from stored rows only.
- **Status:** partial

## 37. What time limits and reviews apply to attachment?
- **Problem:** An attachment stays without review for years.
- **Why India:** BNSS s.107(2) gives a 14-day show-cause; s.107(5) allows an ex-parte interim order only where notice would defeat the object, and it lasts until the s.107(6) order; s.107(8) forfeits unclaimed surplus to the Government.
- **Answer:** Calendar the show-cause hearing; review every hold at 14 and 30 days; record why an interim order is needed.
- **Code:** Case timeline stores the attachment order date and the next review date; the dashboard flags overdue reviews.
- **Status:** open

## 38. How do I map mule accounts by PAN or device?
- **Problem:** The same person uses five accounts and three phones.
- **Why India:** Banks hold PAN/KYC; NPCI and PSP banks hold UPI device/handle records; a legal request is needed. DPDP Act 2023 limits collection to what is necessary for the case.
- **Answer:** Request PAN-linked accounts and device/IP data under s.94 BNSS; store only what the case needs; never build a shadow database of innocent customers.
- **Code:** Access log records who read each sensitive field; PAN/device fields masked in UI and excluded from export unless relevant.
- **Status:** open

## 39. What about a UPI handle or merchant QR?
- **Problem:** A UPI handle looks like a name but can belong to a merchant or a pooling account.
- **Why India:** UPI handles are issued by PSP banks under NPCI rules; a merchant QR settles to a bank account that may aggregate many customers.
- **Answer:** Get the PSP/bank record for the handle and the settlement account; do not assume the display name is the holder.
- **Code:** UPI node stores handle, PSP and linked account; dispatch notice asks the PSP bank for the mapping.
- **Status:** partial

## 40. Who can attach: police, ED, or both?
- **Problem:** A parallel ED attachment and a police freeze hit the same account.
- **Why India:** BNSS s.107 and PMLA s.5/s.17 are separate powers; the ED acts on scheduled offences under PMLA, while the police use BNSS. Duplicate attachments confuse the bank and the court.
- **Answer:** Coordinate early; let one authority hold the asset and the other record the lien; record which authority issued which order.
- **Code:** Case stores `attachment_authority` and an `order_id`; duplicate attachment attempts on the same account show a warning.
- **Status:** open

## 41. What is the real freeze SLA of an Indian exchange?
- **Problem:** The UI promises "freeze in 24 hours".
- **Why India:** Indian exchanges' compliance SLAs vary; most need a police letter/FIR with exact identifiers and may take days. No statute fixes a 24-hour crypto freeze.
- **Answer:** Do not promise a time. Send a complete notice early; follow up with the nodal officer; record the response time as data.
- **Code:** The UI says "request sent; response time not guaranteed"; the case records sent/acknowledged dates; no invented SLA.
- **Status:** open

## 42. Should I auto-freeze a wallet a citizen reports?
- **Problem:** A victim pastes a suspect wallet in the helpdesk and expects it blocked.
- **Why India:** A citizen's report is unverified; freezing on it alone risks hitting an innocent wallet and violates s.107 BNSS process. The citizen's own evidence still deserves preservation.
- **Answer:** Store the address as a lead, preserve the citizen's file, and require officer verification before any notice.
- **Code:** Citizen submission marks wallet `alleged`; the attachment button is disabled until an officer adds a verified basis.
- **Status:** solved
