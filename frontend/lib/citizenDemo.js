// Shared helpers for the citizen demo. Keeping the seeded story in one place is
// what stops the review screen from showing a ₹25,000 recap over a ₹2,85,000
// narrative: the moment Q-Sahayak extracts new facts, the narrative is rebuilt
// from those facts unless the citizen typed their own words.

export const SEEDED_DEMO_NARRATIVE =
  'Received WhatsApp link to a fake institutional USDT trading desk. Transferred ₹2,85,000 via HDFC UPI before realizing withdrawals were blocked and funds moved to CoinDCX.'

export const SEEDED_DEMO_UPI = 'arjun.sharma@okhdfcbank'

/**
 * One factual sentence built only from fields the citizen actually supplied.
 * Used for the review screen, the officer queue and the court packet, so they
 * can never disagree about what was reported.
 */
/**
 * @typedef {{
 *   amount_inr?: number | string,
 *   victim_bank?: string,
 *   utrs?: string[],
 *   suspect_upi?: string,
 *   suspect_wallet?: string,
 *   exchange?: string,
 *   scam_type?: string,
 * }} ComplaintForm
 */

/** @param {ComplaintForm} [form] @returns {string} */
export function composeNarrative(form = {}) {
  const amount = Number(form.amount_inr)
  const hasAmount = Number.isFinite(amount) && amount > 0
  const bank = form.victim_bank && !/^unknown/i.test(form.victim_bank) ? form.victim_bank : ''
  const utr = (form.utrs || []).find(u => u && !String(u).startsWith('UNKNOWN'))
  const suspect = form.suspect_upi || form.suspect_wallet || ''
  const exchange = form.exchange || ''
  const scam = form.scam_type || 'Cyber fraud'

  const parts = [hasAmount ? `${scam}: ₹${amount.toLocaleString('en-IN')} debited` : `${scam}: unauthorised debit reported`]
  if (bank) parts.push(`from ${bank}`)
  if (utr) parts.push(`(UTR ${utr})`)

  let sentence = parts.join(' ')
  if (suspect) sentence += `, routed to ${suspect}`
  if (exchange) sentence += `, onward to ${exchange}`
  return `${sentence}.`
}

/**
 * True when the narrative is still ours to rewrite: empty, the seeded demo
 * story, or text this helper generated from the previous form state.
 */
/** @param {unknown} [current] @param {ComplaintForm} [previousForm] @returns {boolean} */
export function isAutoNarrative(current, previousForm = {}) {
  const text = String(current || '').trim()
  if (!text) return true
  return text === SEEDED_DEMO_NARRATIVE || text === composeNarrative(previousForm)
}

// The chip row is the first thing a citizen touches; it must match the language
// picked in the header even before the first model reply arrives.
/** @type {Record<string, string[]>} */
export const QUICK_REPLY_DEFAULTS = {
  en: ['I lost money on UPI', 'Muje dar lag raha hai', 'Tell me a quick joke to relax', "I don't know my UTR"],
  hi: ['मेरे साथ UPI फ्रॉड हुआ', 'मुझे डर लग रहा है', 'एक छोटा जोक सुनाएँ', 'मुझे UTR नहीं पता'],
  pa: ['ਮੇਰੇ ਨਾਲ UPI ਧੋਖਾਧੜੀ ਹੋਈ', 'ਮੈਨੂੰ ਡਰ ਲੱਗ ਰਿਹਾ ਹੈ', 'ਇੱਕ ਛੋਟਾ ਜੋਕ ਸੁਣਾਓ', 'ਮੈਨੂੰ UTR ਨਹੀਂ ਪਤਾ'],
  ta: ['எனக்கு UPI மோசடி நடந்தது', 'எனக்கு பயமாக இருக்கிறது', 'ஒரு சிறிய நகைச்சுவை சொல்லுங்கள்', 'எனக்கு UTR தெரியாது'],
  te: ['నాకు UPI మోసం జరిగింది', 'నాకు భయంగా ఉంది', 'ఒక చిన్న జోక్ చెప్పండి', 'నాకు UTR తెలియదు'],
  bn: ['আমার সঙ্গে UPI প্রতারণা হয়েছে', 'আমার ভয় লাগছে', 'একটা ছোট জোক বলুন', 'আমার UTR জানা নেই'],
}
