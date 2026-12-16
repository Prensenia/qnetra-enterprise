const BANK_HELPLINES = {
  SBI: { name: 'State Bank of India', numbers: ['1800-11-1109', '1800-1234', '1800-11-2211'] },
  HDFC: { name: 'HDFC Bank', numbers: ['1800-1600', '1800-2600'] },
  ICICI: { name: 'ICICI Bank', numbers: ['1800-2662', '1800-1080'] },
  AXIS: { name: 'Axis Bank', numbers: ['1800-419-5577', '1860-419-5555'] },
  PNB: { name: 'Punjab National Bank', numbers: ['1800-180-2222', '1800-180-2345'] },
  KOTAK: { name: 'Kotak Mahindra Bank', numbers: ['1800-209-0000', '1860-266-2666'] },
  BOB: { name: 'Bank of Baroda', numbers: ['1800-258-4455', '1800-102-4455'] },
  CANARA: { name: 'Canara Bank', numbers: ['1800-103-0018', '1800-425-0018'] },
  UNION: { name: 'Union Bank of India', numbers: ['1800-22-2244', '1800-208-2244'] },
  INDUSIND: { name: 'IndusInd Bank', numbers: ['1860-267-7777', '022-44066666'] },
  YES: { name: 'Yes Bank', numbers: ['1800-1200', '1800-103-5485'] },
  IDFC: { name: 'IDFC First Bank', numbers: ['1800-419-4332', '1860-258-2000'] },
  PAYTM: { name: 'Paytm Payments Bank', numbers: ['0120-4456456'] },
  AIRTEL: { name: 'Airtel Payments Bank', numbers: ['88006-88006'] },
  INDIAPOST: { name: 'India Post Payments Bank', numbers: ['155299'] },
}

// Extraction returns short codes ("SBI", "PNB") while the form stores the full
// option label. Without this the victim-bank select falls back to "Select Bank"
// even though the recap and the freeze card already say SBI.
/** @type {Array<[RegExp, string]>} */
const BANK_ALIASES = [
  [/state bank|\bsbi\b/i, 'State Bank of India (SBI)'],
  [/\bhdfc\b/i, 'HDFC Bank'],
  [/\bicici\b/i, 'ICICI Bank'],
  [/\baxis\b/i, 'Axis Bank'],
  [/punjab national|\bpnb\b/i, 'Punjab National Bank (PNB)'],
  [/\bkotak\b/i, 'Kotak Mahindra Bank'],
  [/bank of baroda|\bbob\b/i, 'Bank of Baroda'],
  [/\bcanara\b/i, 'Canara Bank'],
  [/\bunion\b/i, 'Union Bank of India'],
  [/\bindusind\b/i, 'IndusInd Bank'],
  [/\byes bank\b/i, 'Yes Bank'],
  [/\bidfc\b/i, 'IDFC First Bank'],
  [/\bpaytm\b/i, 'Paytm Payments Bank'],
  [/\bairtel\b/i, 'Airtel Payments Bank'],
]

const BANK_OPTIONS = [
  'State Bank of India (SBI)', 'HDFC Bank', 'ICICI Bank', 'Axis Bank',
  'Punjab National Bank (PNB)', 'Kotak Mahindra Bank', 'Bank of Baroda',
  'Canara Bank', 'Union Bank of India', 'IndusInd Bank', 'Yes Bank',
  'IDFC First Bank', 'Paytm Payments Bank', 'Airtel Payments Bank', 'Other Bank',
]

/**
 * Maps any bank spelling to the exact option label the form renders.
 * @param {unknown} value
 * @returns {string}
 */
export function normalizeBank(value) {
  const raw = String(value || '').trim()
  if (!raw) return ''
  const exact = BANK_OPTIONS.find(o => o.toLowerCase() === raw.toLowerCase())
  if (exact) return exact
  for (const [pattern, label] of BANK_ALIASES) {
    if (pattern.test(raw)) return label
  }
  if (/unknown|other/i.test(raw)) return 'Other Bank'
  // "PhonePe" / "Google Pay" are apps, not banks: leave the field untouched
  // rather than writing a bank the citizen never named.
  return ''
}

/**
 * @param {string | null | undefined} name
 * @returns {{ name: string, numbers: string[] } | null}
 */
export function lookupBank(name) {
  if (!name) return null
  const key = String(name).toUpperCase().replace(/\s/g, '')
  /** @type {Record<string, { name: string, numbers: string[] }>} */
  const table = BANK_HELPLINES
  for (const k in table) {
    if (key.includes(k) || table[k].name.toUpperCase().replace(/\s/g,'').includes(key)) return table[k]
  }
  return null
}
