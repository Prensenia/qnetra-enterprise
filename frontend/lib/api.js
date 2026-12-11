import { buildChain, readChain, writeChain } from './chain'
import { clearSession, sessionGet, sessionSet } from './session'

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

// A PDF build, a large CSV parse or a cold start legitimately takes longer than a
// dashboard read. One 2.5s budget for every call aborted valid work and then
// substituted demo data, so the budgets are explicit.
const DEFAULT_TIMEOUT_MS = 10000
const LONG_TIMEOUT_MS = 30000

const getToken = () => (typeof window !== 'undefined' ? sessionGet('qnetra_token') : null)

// True only when the backend could not be reached at all (Vercel static demo,
// API host down, request aborted/timed out) — not for 4xx/5xx responses.
export function isBackendUnreachable(err) {
  if (!err) return false
  if (err.name === 'AbortError') return true
  if (err instanceof TypeError) return true
  return /failed to fetch|networkerror|network error|load failed|fetch failed|timed? ?out|aborted|econnrefused/i.test(String(err.message || err))
}

// Tells the shell that a real backend answered, so the "sandbox" chip is derived
// from observed behaviour instead of being on forever.
function markBackendLive() {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('qnetra:backend-live'))
}

async function tryFetch(path, options) {
  const controller = new AbortController()
  const { timeoutMs, ...rest } = options || {}
  const id = setTimeout(() => controller.abort(), Number(timeoutMs) || DEFAULT_TIMEOUT_MS)
  try {
    const token = getToken()
    const headers = { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(rest.headers || {}) }
    const res = await fetch(`${API}${path}`, { ...rest, headers, signal: controller.signal })
    clearTimeout(id)
    if (!res.ok) {
      // An expired or revoked token is detected here, once, for every caller:
      // drop the session and send the officer back to sign-in instead of showing
      // a screen full of 401 panels.
      if (res.status === 401 && !path.startsWith('/api/v1/auth') && typeof window !== 'undefined' && getToken()) {
        clearSession()
        window.location.assign('/login')
      }
      const body = await res.text()
      const error = new Error(body || `HTTP ${res.status}`)
      error.status = res.status
      throw error
    }
    const data = await res.json()
    markBackendLive()
    return data
  } catch (e) {
    clearTimeout(id)
    throw e
  }
}

export async function api(path, options = {}) {
  return tryFetch(path, options)
}

// ---------------------------------------------------------------------------
// Demo fallback data (used only when the backend is unreachable, e.g. on Vercel)
// Victim -> SBI UTR 420192830192 -> WazirX -> 0xA7F367e92d11b890 -> Bridge/Mixer
// ---------------------------------------------------------------------------

const DEMO_CHAIN = {
  nodes: [
    { id: 'victim_sbi_9812', type: 'Victim', label: 'Victim (SBI UPI)', risk_score: 5 },
    { id: 'SBI-9920182', type: 'Bank', label: 'SBI Bank (UTR 420192830192, ₹4,70,000)', risk_score: 40 },
    { id: '0xCEX_WazirX_Hot', type: 'Exchange', label: 'WazirX Deposit', risk_score: 65 },
    { id: '0xA7F367e92d11b890', type: 'CryptoWallet', label: 'Primary Mule Wallet', risk_score: 70 },
    { id: '0xBridge_Polygon_ETH', type: 'Bridge', label: 'Polygon → ETH Bridge', risk_score: 85 },
    { id: '0xMixer_Tornado_Pool', type: 'Mixer', label: 'Mixer (Tornado-style)', risk_score: 95 },
  ],
  edges: [
    { id: 'demo-e1', source: 'victim_sbi_9812', target: 'SBI-9920182', amount: 470000, asset: 'INR', token: 'INR', tx_hash: '0xabc1', timestamp: '2026-09-08T10:31:04+05:30' },
    // pre_balance is the balance already sitting in the receiving account, which
    // is what dilutes the tainted share: 60% of the proceeds decays to 24% at the
    // exchange hot wallet and 12% at the mule wallet. The graph labels and the
    // dossier annexure both come from this one recurrence.
    { id: 'demo-e2', source: 'SBI-9920182', target: '0xCEX_WazirX_Hot', amount: 470000, asset: 'INR', token: 'INR', pre_balance: 705000, tx_hash: '0xabc2', timestamp: '2026-09-08T10:32:00+05:30' },
    { id: 'demo-e3', source: '0xCEX_WazirX_Hot', target: '0xA7F367e92d11b890', amount: 5200, asset: 'USDT', token: 'USDT', pre_balance: 5200, tx_hash: '0xabc3', timestamp: '2026-09-08T10:33:00+05:30' },
    { id: 'demo-e4', source: '0xA7F367e92d11b890', target: '0xBridge_Polygon_ETH', amount: 2000, asset: 'USDT', token: 'USDT', pre_balance: 0, tx_hash: '0xabc4', timestamp: '2026-09-08T10:34:00+05:30' },
    { id: 'demo-e5', source: '0xA7F367e92d11b890', target: '0xMixer_Tornado_Pool', amount: 3200, asset: 'USDT', token: 'USDT', pre_balance: 0, tx_hash: '0xabc5', timestamp: '2026-09-08T10:35:00+05:30' },
  ],
}

const LEGAL_DISCLAIMER =
  'This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.'

function IsoStamp(epochMs) {
  const d = new Date(epochMs)
  const p = n => String(n).padStart(2, '0')
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}+05:30`
}

function demoHops() {
  return { nodes: [...DEMO_CHAIN.nodes], edges: [...DEMO_CHAIN.edges], source: 'demo_fallback' }
}

function demoRisk(walletId) {
  const node = DEMO_CHAIN.nodes.find(n => n.id === walletId) || DEMO_CHAIN.nodes[0]
  const score = Number.isFinite(Number(node.risk_score)) ? Number(node.risk_score) : 0
  const level = score >= 70 ? 'CRITICAL' : score >= 45 ? 'HIGH' : score >= 25 ? 'MEDIUM' : 'LOW'
  // Only fields the pilot dataset actually contains. KYC, FIU registration
  // numbers and nodal addresses are not asserted for a demo record.
  return {
    wallet_address: walletId,
    overall_score: score,
    risk_level: level,
    score_breakdown: {},
    risk_reasons: [],
    risk_tier: level,
    source: 'demo_fallback',
    legal_disclaimer: LEGAL_DISCLAIMER,
  }
}

// One recurrence, used by the calculator, the graph labels and the dossier
// annexure: newRatio = received x priorRatio / (preBalance + received).
function offsetDilution(initialRatio, hops) {
  let ratio = initialRatio
  const steps = hops.map(h => {
    const pre = Number(h.pre_balance) || 0
    const amount = Number(h.received_amount) || 0
    const after = pre + amount > 0 ? (amount * ratio) / (pre + amount) : ratio
    ratio = after
    return {
      wallet_address: h.wallet_address,
      pre_balance: pre,
      received_amount: amount,
      new_ratio: after,
    }
  })
  return { steps, finalRatio: ratio }
}

function demoDilution(payload = {}) {
  const requested = Array.isArray(payload?.hops) && payload.hops.length ? payload.hops : null
  const hops = requested || DEMO_CHAIN.edges.map(e => ({
    wallet_address: e.target,
    pre_balance: Number(e.pre_balance) || 0,
    received_amount: e.amount,
  }))
  let initial = Number(payload?.initial_taint_ratio)
  if (!Number.isFinite(initial) || initial <= 0 || initial > 1) initial = 0.6
  const { steps, finalRatio } = offsetDilution(initial, hops)
  return {
    initial_taint_ratio: initial,
    steps,
    final_ratio: finalRatio,
    source: requested ? 'on_device' : 'demo_fallback',
    legal_disclaimer: LEGAL_DISCLAIMER,
  }
}

function demoIstStamp(minutesAgo = 0) {
  const ist = new Date(Date.now() - minutesAgo * 60 * 1000 + 5.5 * 60 * 60 * 1000)
  const p = n => String(n).padStart(2, '0')
  return `${ist.getUTCFullYear()}-${p(ist.getUTCMonth() + 1)}-${p(ist.getUTCDate())}T${p(ist.getUTCHours())}:${p(ist.getUTCMinutes())}:${p(ist.getUTCSeconds())}+05:30`
}

// Offline ledger. It is sealed once per tab and stored, so an edit to a stored
// entry is not silently re-sealed. The server chain is used whenever the API
// answers; this exists only for the hosted demo without a backend.
async function demoAuditTrail(caseId) {
  const stored = readChain(caseId)
  if (stored.length) return { case_id: caseId, entries: stored, evidence: [], source: 'demo_fallback' }
  const seeded = [
    { action: 'CASE_OPENED', actor_id: 'admin@cybernautics.in', role: 'Lead Investigator', timestamp_utc: demoIstStamp(10), details: 'Case opened' },
    { action: 'EVIDENCE_UPLOAD', actor_id: 'victim.demo@citizen.in', role: 'Citizen', timestamp_utc: demoIstStamp(6), details: 'sbi_statement_420192830192.csv' },
  ].map(e => ({ ...e, id: `${caseId}:${e.action}`, case_id: caseId, client_ip: '' }))
  const entries = await buildChain(seeded)
  writeChain(caseId, entries)
  return { case_id: caseId, entries, evidence: [], source: 'demo_fallback' }
}

export async function fetchWalletHops(walletId) {
  try {
    return await api(`/api/hops/${encodeURIComponent(walletId)}`)
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return demoHops()
  }
}

export async function fetchWalletRisk(walletId) {
  try {
    return await api(`/api/risk/${encodeURIComponent(walletId)}`)
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return demoRisk(walletId)
  }
}

export async function calculateDilution(payload) {
  try {
    return await api('/api/dilution/calculate', { method: 'POST', body: JSON.stringify(payload) })
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return demoDilution(payload)
  }
}

// The Section 63(4) dossier is produced by the server, from the evidence rows it
// holds. There is no browser-made certificate: a fabricated court document is
// worse than an error message, so a failure here is reported and nothing is
// downloaded.
export async function exportBsaPdf(payload = {}) {
  const caseId = payload.case_id || 'case'
  const token = getToken()
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), LONG_TIMEOUT_MS)
  try {
    const res = await fetch(`${API}/api/report/sec63-pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(payload),
      signal: controller.signal,
    })
    if (!res.ok) {
      const body = await res.text()
      let detail = body
      try { detail = JSON.parse(body).detail || body } catch {}
      const error = new Error(detail || `HTTP ${res.status}`)
      error.status = res.status
      throw error
    }
    markBackendLive()
    return { blob: await res.blob(), filename: `${caseId}_sec63_dossier.pdf` }
  } finally {
    clearTimeout(timer)
  }
}

export async function fetchCaseAuditTrail(caseId) {
  try {
    const data = await api(`/api/v1/cases/${encodeURIComponent(caseId)}/audit-trail`)
    return {
      case_id: caseId,
      entries: data.entries || [],
      evidence: data.evidence || [],
      source: 'server',
    }
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return demoAuditTrail(caseId)
  }
}

// Multipart upload (evidence, CSV batch). Kept next to `api` so every request
// carries the same token, base URL and timeout.
export async function uploadForm(path, formData) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), LONG_TIMEOUT_MS)
  try {
    const token = getToken()
    const res = await fetch(`${API}${path}`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: formData,
      signal: controller.signal,
    })
    if (!res.ok) {
      const body = await res.text()
      const error = new Error(body || `HTTP ${res.status}`)
      error.status = res.status
      throw error
    }
    markBackendLive()
    return res.json()
  } finally {
    clearTimeout(timer)
  }
}

export async function fetchCitizenCase(caseId) {
  try {
    return await api(`/api/v1/citizen/cases/${encodeURIComponent(caseId)}`)
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return listDemoCases().find(c => c.case_id === caseId) || null
  }
}

// ---------------------------------------------------------------------------
// Citizen case registration fallback (Vercel / offline demo)
// The complaint is stored on the device so the acknowledgement receipt,
// case id and my-cases list all keep working without the FastAPI host.
// ---------------------------------------------------------------------------

const DEMO_CASES_KEY = 'qnetra_demo_cases'

export function listDemoCases() {
  if (typeof window === 'undefined') return []
  try {
    const rows = JSON.parse(window.localStorage.getItem(DEMO_CASES_KEY) || '[]')
    return Array.isArray(rows) ? rows : []
  } catch {
    return []
  }
}

function nextDemoCaseId() {
  // Same prefix the officer queue uses, so the acknowledgement receipt and the
  // officer view name one case instead of looking like two separate ones.
  return `CYB-2026-${String(101 + listDemoCases().length).padStart(3, '0')}`
}

function saveDemoCase(payload = {}, files = []) {
  const record = {
    case_id: payload.case_id || nextDemoCaseId(),
    status: 'SUBMITTED',
    scam_type: payload.scam_type || 'Cyber fraud',
    amount_inr: Number(payload.amount_inr || 0),
    description: payload.narrative || '',
    ncrp_id: payload.ncrp_id || '',
    victim_bank: payload.victim_bank || '',
    victim_upi: payload.victim_upi || '',
    suspect_upi: payload.suspect_upi || '',
    suspect_wallet: payload.suspect_wallet || '',
    exchange: payload.exchange || '',
    complainant: { name: payload.complainant_name || '', email: payload.email || '', mobile: payload.mobile || '', city: payload.city || '' },
    utrs: payload.utrs || [],
    evidence: files,
    // ISO for arithmetic (the officer queue's SLA clock) alongside the IST label
    // the receipt prints; without it a new complaint rendered as "no timestamp".
    created_at: new Date().toISOString(),
    created_at_ist: new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }),
    source: 'demo_fallback',
    legal_disclaimer: LEGAL_DISCLAIMER,
  }
  const rest = listDemoCases().filter(c => c.case_id !== record.case_id)
  window.localStorage.setItem(DEMO_CASES_KEY, JSON.stringify([record, ...rest].slice(0, 50)))
  return record
}

export async function createCitizenCase(payload = {}, files = []) {
  try {
    const res = await api('/api/v1/citizen/cases', { method: 'POST', body: JSON.stringify(payload), timeoutMs: LONG_TIMEOUT_MS })
    return { ...res, demo: false }
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    const record = saveDemoCase(payload, files)
    return { case_id: record.case_id, case: record, demo: true }
  }
}
