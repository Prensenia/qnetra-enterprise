// Spoken narration for the product. Each beat is one short paragraph so the
// voice guide stays under ~12 seconds per step and the caption always fits.

const NARRATIONS = {
  dashboard: [
    {
      title: 'Officer Command Dashboard',
      text: 'This is where an Investigating Officer starts the day. Every open cyber-fraud case in one queue, already triaged, with the money trail attached.',
    },
    {
      title: 'The four numbers that matter',
      text: 'Active investigations, traced fiat, traced crypto, and mule or exchange clusters. Every card is a sum over the case queue the server returned, so the cards and the rows underneath can never disagree.',
    },
    {
      title: 'Nothing here is typed by hand',
      text: 'A citizen submits a complaint. The deterministic engine extracts the UTR, the amount and the bank, writes the graph from those fields, and the case appears here marked as a new submission before the officer has opened a single file.',
    },
    {
      title: 'Evidence that survives court',
      text: 'The chain-of-custody ledger below hash-chains every action on the case on the server. The badge shows the server verdict over the keyed chain and its anchor table. That is what Section 63 of the Bharatiya Sakshya Adhiniyam asks for.',
    },
    {
      title: 'Where to act first',
      text: 'Exposure by risk tier tells the officer which case to freeze first. Critical cases at the top, rupees in scope underneath, so the golden hour goes to the case where the money is still recoverable.',
    },
  ],
  investigate: [
    {
      title: 'The investigation workbench',
      text: 'Three panes. Evidence and custody on the left, the money movement in the middle, the reasoning and the law on the right.',
    },
    {
      title: 'One trail, end to end',
      text: 'Every hop on this canvas comes from the case document: the complaint fields or the bank statements you uploaded. No hop is added to fill the screen, so an empty trail stays empty.',
    },
    {
      title: 'A score you can defend',
      text: 'The wallet score comes from fixed rules on this stored trail: mixer exposure, scam-cluster proximity, bridge crossing and rapid fan-out. Every point names the node or edge that produced it, and a wallet no rule touches stays low or unscored.',
    },
    {
      title: 'The hash is the handcuff',
      text: 'Upload the bank statement and its SHA-256 digest is computed in the browser, logged immutably, and shown against the ledger. If anyone edits the file later, the digest no longer matches.',
    },
    {
      title: 'Freeze only what is tainted',
      text: 'Proportional dilution answers the question courts actually ask: how much of this downstream balance is dirty? The tainted amount stays the same while its share of the balance falls on each hop, so the freeze order asks for the tainted share, not the whole account.',
    },
    {
      title: 'The dossier',
      text: 'One click produces the Section 63(4) certificate with the evidence table, the risk reasoning and the dilution maths. The server re-hashes every stored evidence file before it issues the document, and it carries the line that this is a lead, not a finding of guilt.',
    },
  ],
  helpdesk: [
    {
      title: 'Golden Hour helpdesk',
      text: 'You have lost money to a cyber scam. This screen exists for the next sixty minutes, because that is when the money can still be stopped.',
    },
    {
      title: 'The countdown is the whole product',
      text: 'The clock at the top is the golden hour. Reporting inside it gives the strongest chance of a bank lien hold, which is the difference between a recovery and a case file.',
    },
    {
      title: 'Three steps, no legal language',
      text: 'What happened, which bank and UTR, then review and submit. If you do not know the bank, UPI ID or wallet, tap I do not know and the complaint still moves forward.',
    },
    {
      title: 'Q-Sahayak fills the form with you',
      text: 'Paste the debit SMS or just describe what happened. Q-Sahayak pulls out the UTR, the amount, the bank and the wallet, and answers in your language. You are never asked to type a hash or read a statute.',
    },
    {
      title: 'Two calls that matter right now',
      text: 'Call 1930, the national cyber helpline, and call your bank fraud desk. The emergency card below shows both numbers the moment you pick your bank.',
    },
  ],
  tools: [
    {
      title: 'Forensic tools',
      text: 'The same scoring, dilution and ingestion endpoints the case workspace uses, exposed for an analyst to test a hypothesis without opening a case.',
    },
    {
      title: 'Scoring is explainable by design',
      text: 'Four rules, fixed weights, one reason string per rule, computed from the stored case graph. Ask why a wallet scored seventy and the answer is on screen, not inside a model.',
    },
    {
      title: 'Dilution protects innocent money',
      text: 'The calculator shows the tainted proportion after each hop. That number is what a freeze notice may lawfully claim.',
    },
  ],
  vasp: [
    {
      title: 'VASP and exchange directory',
      text: 'Every exchange card on this screen is read from the server directory. There is no bundled fallback copy, so if the server is down you see an error and a retry button, never a stale contact.',
    },
    {
      title: 'What each card carries',
      text: 'FIU-IND registration status and reporting entity ID, the nodal compliance email, the Section 94 BNSS freeze SLA, the KYC note and the risk tier.',
    },
  ],
  dispatch: [
    {
      title: 'Action and legal dispatch',
      text: 'Addressees are resolved from the bank, UPI and exchange nodes of this case, and the attached evidence list comes from the case custody ledger.',
    },
    {
      title: 'Draft first, then serve',
      text: 'The notice preview is marked as a draft until the server generates notice text for this case. The restoration packet is an application under Section 107 BNSS 2023 that names only the institutions on screen.',
    },
    {
      title: 'Read-only auditor mode',
      text: 'A compliance auditor can read every panel, but drafting and downloading are refused by the screen and by the server.',
    },
  ],
  receipt: [
    {
      title: 'Victim acknowledgement receipt',
      text: 'This receipt shows the case id the server assigned, every evidence file with its server SHA-256 digest, and the time the complaint was filed.',
    },
    {
      title: 'Two numbers to call now',
      text: 'Call 1930, the national cyber helpline, and the fraud desk of your bank. Tap either number to dial. Keep this case id for every follow-up.',
    },
  ],
  'my-cases': [
    {
      title: 'My cases',
      text: 'Each card is a complaint filed from this account, read live from the server. Open the receipt for the evidence hashes or use the actions below.',
    },
    {
      title: 'Documents you can download',
      text: 'The RBI compensation letter, the Section 107 BNSS restoration packet and the same-day bank dispute email are generated from the case details of that card.',
    },
  ],
  settings: [
    {
      title: 'Bring your own model key',
      text: 'Provider keys are encrypted in the database and never returned to the browser. Only a masked hint and a fingerprint are shown after a key is saved.',
    },
    {
      title: 'Model calls stay off by default',
      text: 'Saving a key does not send case data anywhere. Model calls turn on only after an officer records the data-localisation acknowledgement and enables the provider on the server.',
    },
  ],
}

const NARRATION_HI = {
  helpdesk: [
    {
      title: 'गोल्डन आवर हेल्पडेस्क',
      text: 'आपके साथ साइबर धोखाधड़ी हुई है। यह स्क्रीन अगले साठ मिनट के लिए है, क्योंकि इसी समय पैसा रोका जा सकता है।',
    },
    {
      title: 'उलटी गिनती ही असली उत्पाद है',
      text: 'ऊपर चल रही घड़ी गोल्डन आवर है। इसी समय शिकायत करने पर बैंक लियन लगने की संभावना सबसे अधिक होती है।',
    },
    {
      title: 'तीन कदम, कोई कानूनी भाषा नहीं',
      text: 'क्या हुआ, कौन सा बैंक और UTR, फिर समीक्षा करके जमा करें। कोई जानकारी न हो तो "मुझे नहीं पता" दबाएँ, केस फिर भी आगे बढ़ेगा।',
    },
    {
      title: 'क्यू-सहायक आपके साथ फॉर्म भरता है',
      text: 'डेबिट SMS पेस्ट करें या घटना बताएँ। क्यू-सहायक UTR, राशि, बैंक और वॉलेट निकाल लेता है और आपकी भाषा में जवाब देता है।',
    },
    {
      title: 'अभी दो कॉल ज़रूरी हैं',
      text: '1930 पर कॉल करें और अपने बैंक के फ्रॉड डेस्क को भी सूचित करें। बैंक चुनते ही दोनों नंबर नीचे दिख जाएंगे।',
    },
  ],
}

/**
 * @param {string} screen
 * @param {string} [lang]
 * @returns {{ title: string, text: string }[]}
 */
export function getNarration(screen, lang) {
  /** @type {Record<string, { title: string, text: string }[]>} */
  const narr = NARRATIONS
  /** @type {Record<string, { title: string, text: string }[]>} */
  const hi = NARRATION_HI
  if (lang === 'hi' && hi[screen]) return hi[screen]
  return narr[screen] || []
}
