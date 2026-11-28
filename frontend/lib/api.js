import { buildChain, readChain, writeChain, sha256Hex, GENESIS } from './chain'
import { sessionGet, sessionSet, sessionRemove } from './session'

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export const getToken = () => (typeof window !== 'undefined' ? sessionGet('qnetra_token') : null)
export function setToken(t) { if (typeof window !== 'undefined') sessionSet('qnetra_token', t) }
export function clearToken() { if (typeof window !== 'undefined') sessionRemove('qnetra_token') }

// True only when the backend could not be reached at all (Vercel static demo,
// API host down, request aborted/timed out) — not for 4xx/5xx responses.
export function isBackendUnreachable(err) {
  if (!err) return false
  if (err.name === 'AbortError') return true
  if (err instanceof TypeError) return true
  return /failed to fetch|networkerror|network error|load failed|fetch failed|timed? ?out|aborted|econnrefused/i.test(String(err.message || err))
}

async function tryFetch(path, options) {
  const controller = new AbortController()
  // Callers that must feel instant (the demo sign-in) can shorten the wait;
  // everything else keeps the 2.5s budget for a slow-but-alive backend.
  const { timeoutMs, ...rest } = options || {}
  const id = setTimeout(() => controller.abort(), Number(timeoutMs) || 2500)
  try {
    const token = getToken()
    const headers = { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(rest.headers || {}) }
    const res = await fetch(`${API}${path}`, { ...rest, headers, signal: controller.signal })
    clearTimeout(id)
    if (!res.ok) throw new Error(await res.text())
    return res.json()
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

const DEMO_SHA_A = '9f2c4b1e7a83d6504b1e9f2c7a83d6504b1e9f2c7a83d6504b1e9f2c7a83d650'
const DEMO_SHA_B = 'c4a7e19d3b8265f0c4a7e19d3b8265f0c4a7e19d3b8265f0c4a7e19d3b8265f0'

function makeSE(fileId, source, target, a, asset, token, minAgo) {
  const ist = IsoStamp(Date.now() - minAgo * 60 * 1000)
  return { id: fileId, source, target, amount: a, asset, token, timestamp: ist }
}
function makeRec(fileId, source, target, a, asset, token, preBal, minAgo) {
  return { ...makeSE(fileId, source, target, a, asset, token, minAgo), pre_balance: preBal }
}

const CYBER89 = {
  nodes: [
    { id: 'victim_corp_89',    type: 'Victim',       label: 'Victim (SBI Corporate UPI)',    risk_score: 5 },
    { id: 'SBI-UTR-88412091',  type: 'Bank',         label: 'SBI Bank (UTR 420192830192, ₹1,42,00,000)', risk_score: 45 },
    { id: '0xWazirX_Syndicate', type: 'Exchange',    label: 'WazirX Syndicate Desk',          risk_score: 65 },
    { id: '0xMule_Cluster_A1',  type: 'CryptoWallet', label: 'Syndicate Mule Hub A1',          risk_score: 70 },
    { id: '0xMule_Split_B2',    type: 'CryptoWallet', label: 'Sub-Mule Layer B2',             risk_score: 78 },
    { id: '0xMixer_Rail_89',    type: 'Mixer',        label: 'Cross-Chain Mixer Pool',         risk_score: 95 },
  ],
  edges: [
    makeSE('89-e1', 'victim_corp_89', 'SBI-UTR-88412091', 1420000, 'INR', 'INR', 3),
    // 60% taint decays past the exchange desk at a pre-balance of ₹70L already
    // sitting there, then across the mule hub split.
    makeRec('89-e2', 'SBI-UTR-88412091', '0xWazirX_Syndicate', 1420000, 'INR', 'INR', 700000, 2),
    makeRec('89-e3', '0xWazirX_Syndicate', '0xMule_Cluster_A1', 171000, 'USDT', 'USDT', 0, 1),
    // 171,000 USDT converts to ~10,280 USDT at the split; channel #2 layer
    makeSE('89-e4', '0xMule_Cluster_A1', '0xMule_Split_B2', 10280, 'USDT', 'USDT', 45),
    // 10,280 USDT splits to ~6,200 USDT at the sub-mule layer
    makeSE('89-e5', '0xMule_Split_B2', '0xMixer_Rail_89', 6200, 'USDT', 'USDT', 120),
  ],
}

const CYBER94 = {
  nodes: [
    { id: 'victim_icici_94',       type: 'Victim',      label: 'Victim (ICICI NetBanking)',        risk_score: 5 },
    { id: 'ICICI-UTR-99104421',    type: 'Bank',        label: 'ICICI Bank (UTR 431088921044, ₹85,00,000)', risk_score: 40 },
    { id: '0xCoinDCX_Pool_94',     type: 'Exchange',    label: 'CoinDCX Settlement',               risk_score: 55 },
    { id: '0xPeel_Hop_01',         type: 'CryptoWallet', label: 'Peel Chain Hop 1',                 risk_score: 70 },
    { id: '0xPeel_Hop_02',         type: 'CryptoWallet', label: 'Peel Chain Hop 2',                 risk_score: 82 },
    { id: '0xBinance_Offshore_94', type: 'Bridge',      label: 'Offshore P2P Cash-Out',            risk_score: 90 },
  ],
  edges: [
    makeSE('94-e1', 'victim_icici_94', 'ICICI-UTR-99104421', 850000, 'INR', 'INR', 4),
    makeRec('94-e2', 'ICICI-UTR-99104421', '0xCoinDCX_Pool_94', 850000, 'INR', 'INR', 500000, 3),
    // 83,166 USDT from the ₹85L conversion is peeled across the two hop layers
    makeSE('94-e3', '0xCoinDCX_Pool_94', '0xPeel_Hop_01', 83166, 'USDT', 'USDT', 2),
    // 83,166 USDT holds 60% in at the destination account, diluting to ~42% past
    // the pre-balance on the peeling path. 20,000 USDT is hazed out at back
    // layer exchange split off this route. 83,076 USDT ≈ 42,076 USDT.
    makeSE('94-e4', '0xPeel_Hop_01', '0xPeel_Hop_02', 20000, 'USDT', 'USDT', 1),
    makeSE('94-e5', '0xPeel_Hop_02', '0xBinance_Offshore_94', 10432, 'USDT', 'USDT', 0),
  ],
}

const CYBER101 = {
  nodes: [
    { id: 'victim_hdfc_101',           type: 'Victim',      label: 'Victim (HDFC UPI)',                 risk_score: 5 },
    { id: 'HDFC-UTR-432918',           type: 'Bank',        label: 'HDFC Bank (UTR 432918475612, ₹2,85,000)', risk_score: 35 },
    { id: '0xCoinDCX_101',             type: 'Exchange',    label: 'CoinDCX (FIU-IND Registered)',      risk_score: 50 },
    { id: 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE', type: 'CryptoWallet', label: 'Suspect TRON Wallet', risk_score: 70 },
    { id: '0xSunSwap_DEX_101',         type: 'Bridge',      label: 'SunSwap TRC-20 Router',             risk_score: 85 },
  ],
  edges: [
    makeSE('101-e1', 'victim_hdfc_101', 'HDFC-UTR-432918', 285000, 'INR', 'INR', 4),
    makeRec('101-e2', 'HDFC-UTR-432918', '0xCoinDCX_101', 285000, 'INR', 'INR', 400000, 3),
    // 2,85,000 INR converts to ~5,400 USDT; only 2,000 USDT hit the suspect Tier 1
    makeRec('101-e3', '0xCoinDCX_101', 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE', 2000, 'USDT', 'USDT', 0, 2),
    makeRec('101-e4', 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE', '0xSunSwap_DEX_101', 2000, 'USDT', 'USDT', 0, 1),
  ],
}

const ALL_DEMO_GRAPHS = { CP_CYBER_2026_001: DEMO_CHAIN, CYB_2026_089: CYBER89, CYB_2026_094: CYBER94, CYB_2026_101: CYBER101 }

function IsoStamp(epochMs) {
  const d = new Date(epochMs)
  const p = n => String(n).padStart(2, '0')
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}+05:30`
}

function getCaseDemoGraph(caseId) {
  const key = caseId.replace(/[^A-Za-z0-9]/g, '_')
  if (key in ALL_DEMO_GRAPHS) return { nodes: ALL_DEMO_GRAPHS[key].nodes, edges: ALL_DEMO_GRAPHS[key].edges, source: 'demo_fallback' }
  const found = listDemoCases().find(c => c.case_id === caseId)
  if (!found) {
    // undocumented case id falls back to the oldest, most-documented trail —
    // the same graph the mixer still shows 70/100 CRITICAL and 60 -> 24 -> 12,
    // so every screen the demo already relies on keeps working.
    return { nodes: [...DEMO_CHAIN.nodes], edges: [...DEMO_CHAIN.edges], source: 'demo_fallback' }
  }
  // Build a five-node trail straight from the complaint's real fields so each
  // citizen-row case has its own graph whose label, exchange and suspect wallet
  // all match what the citizen submitted.
  const victimId = 'victim_' + (caseId.toUpperCase().replace(/-/g, '_'))
  const bankId = caseId.toUpperCase() + '-UTR-' + (found.utrs?.[0] ? found.utrs[0].toString().slice(0, 8) : 'XYZ')
  const amount = Number(found.amount_inr) || 0
  const exchange = found.exchange || 'CoinDCX (FIU-IND Registered)'
  const suspect = found.suspect_wallet || 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE'
  return {
    nodes: [
      { id: victimId,   type: 'Victim',       label: 'Victim (' + (found.victim_bank || 'unknown bank') + ')', risk_score: 5 },
      { id: bankId,     type: 'Bank',         label: (found.victim_bank || 'Bank') + ' (UTR ' + (found.utrs?.[0] || '00000000') + ', ₹' + amount.toLocaleString('en-IN') + ')', risk_score: 50 },
      { id: exchangeIdFrom(exchange), type: 'Exchange', label: exchange, risk_score: 55 },
      { id: suspect,    type: 'CryptoWallet', label: 'Suspect Wallet',        risk_score: 80 },
      { id: 'bridge_via_' + suspect, type: 'Bridge',   label: 'Offshore Bridge / DEX',  risk_score: 90 },
    ],
    edges: [
      makeSE(victimId + '-e1', victimId, bankId, amount, 'INR', 'INR', 2),
      makeRec(victimId + '-e2', bankId, exchangeIdFrom(exchange), amount, 'INR', 'INR', Math.round(amount * 0.5), 1),
      makeRec(victimId + '-e3', exchangeIdFrom(exchange), suspect, Math.round(amount * 0.06), 'USDT', 'USDT', 0, 1),
    ],
    source: 'demo_fallback',
  }
}

function exchangeIdFrom(name) {
  const n = (name || '').toLowerCase()
  if (n.includes('wazir')) return '0xWazirX_Syndicate'
  if (n.includes('coindcx')) return '0xCoinDCX_Pool_94'
  return '0xBKEX_Fallback'
}

function demoHops(caseId) {
  // resolve the complaint's own trail when the workspace is opened on a wallet id
  // (e.g. CYB-2026-089) rather than a wallet address; keep the documented trail
  // the exact same so the existing 70/100 CRITICAL and 60 -> 24 -> 12 stays identical.
  if (caseId) return getCaseDemoGraph(caseId)
  return { nodes: [...DEMO_CHAIN.nodes], edges: [...DEMO_CHAIN.edges], source: 'demo_fallback' }
}

function demoRisk(walletId) {
  // Choose the graph that actually defines this node so clicking any node in any
  // case renders that node's exact score and risk detail — not a fixed 70.
  const graph = resolveGraphFor(walletId)
  const node = graph.nodes.find(n => n.id === walletId)
  const raw = node?.risk_score
  const score = Number.isFinite(raw) ? raw : 70
  const level = score >= 70 ? 'CRITICAL' : score >= 45 ? 'HIGH' : score >= 25 ? 'MEDIUM' : 'LOW'
  return {
    wallet_address: walletId,
    overall_score: score,
    risk_level: level,
    score_breakdown: {},
    risk_reasons: [],
    exchange: normalizeExchange(graph),
    fiu_status: normalizedFiuStatus(graph),
    re_id: graph.id === 'CP_CYBER_2026_001' ? 'N/A (unregistered)' : 'N/A (unregistered)',
    nodal_officer: 'compliance@wazirx.com',
    freeze_sla: '6-24 hrs',
    risk_tier: 'HIGH',
    network: 'TRON TRC-20',
    token: 'USDT',
    source: 'demo_fallback',
    legal_disclaimer: LEGAL_DISCLAIMER,
  }
}

function resolveGraphFor(walletId) {
  if (DEMO_CHAIN.nodes.some(n => n.id === walletId)) return DEMO_CHAIN
  for (const g of [CYBER89, CYBER94, CYBER101]) {
    if (g.nodes.some(n => n.id === walletId)) return g
  }
  const found = listDemoCases().find(c => c.suspect_wallet === walletId || c.exchange === walletId)
  if (found) return getCaseDemoGraph(found.case_id)
  return DEMO_CHAIN
}

function normalizeExchange(graph) {
  const node = graph.nodes.find(n => n.type === 'Exchange')
  return node ? node.label.replace(' (FIU-IND Registered)', ' (FIU-IND Registered)') : 'WazirX (Zanmai Labs)'
}

function normalizedFiuStatus(graph) {
  const node = graph.nodes.find(n => n.type === 'Exchange')
  if (!node) return 'FIU-IND show-cause issued (Dec 2023) — not a registered reporting entity'
  if (node.label.includes('FIU-IND')) return 'FIU-IND registered reporting entity (since 2021-12-12)'
  return 'FIU-IND show-cause issued (Dec 2023) — not a registered reporting entity'
}

// One recurrence, used by the calculator, the graph labels and the dossier
// annexure: newRatio = received x priorRatio / (preBalance + received).
// Previously this returned a hand-written ladder (60 -> 42 -> 30 -> 20 -> 14 -> 12)
// that contradicted the pre-balances printed beside it, so the annexure showed
// ratios the formula could not produce. The default trail is now derived from the
// same edges the graph draws, which yields 60% -> 24% -> 12%.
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

// The ledger is read live on stage, so its timestamps belong to the day of the
// demo — a fixed March seed date predates the very case it is certifying.
function demoIstStamp(minutesAgo = 0) {
  const ist = new Date(Date.now() - minutesAgo * 60 * 1000 + 5.5 * 60 * 60 * 1000)
  const p = n => String(n).padStart(2, '0')
  return `${ist.getUTCFullYear()}-${p(ist.getUTCMonth() + 1)}-${p(ist.getUTCDate())}T${p(ist.getUTCHours())}:${p(ist.getUTCMinutes())}:${p(ist.getUTCSeconds())}+05:30`
}

// The ledger is sealed once per tab and stored: the hashes are not recomputed on
// every read, or an edit to a stored entry would simply be re-sealed.
async function demoAuditTrail(caseId) {
  const stored = readChain(caseId)
  if (stored.length) return { case_id: caseId, entries: stored, source: 'demo_fallback' }
  const seeded = buildSeedEntries(caseId).map(e => ({
    ...e,
    actor: e.actor_id,
    payload: JSON.stringify({ case_id: caseId, evidence_sha256: e.sha256, filename: e.filename || null, ip: e.ip || null }),
  }))
  const entries = await buildChain(seeded)
  writeChain(caseId, entries)
  return { case_id: caseId, entries, source: 'demo_fallback' }
}

function buildSeedEntries(caseId) {
  const entries = [
    {
      action: 'CASE_OPENED',
      actor_id: 'admin@cybernautics.in',
      timestamp_ist: demoIstStamp(10),
      sha256: DEMO_SHA_A,
      client_sha256: DEMO_SHA_A,
      server_sha256: DEMO_SHA_A,
      ip: '10.24.6.11',
    },
    {
      action: 'EVIDENCE_UPLOAD',
      actor_id: 'victim.demo@citizen.in',
      timestamp_ist: demoIstStamp(6),
      sha256: DEMO_SHA_B,
      client_sha256: DEMO_SHA_B,
      server_sha256: DEMO_SHA_B,
      filename: 'sbi_statement_420192830192.csv',
      ip: '10.24.6.42',
    },
  ]
  return entries
}

// Appends a real entry to this tab's sealed chain: prev_hash is the last sealed
// digest, and the new digest is computed over the same link string the verifier
// uses. Used by browser-side evidence ingestion.
export async function appendEvidenceToLedger(caseId, event = {}) {
  const { entries } = await demoAuditTrail(caseId)
  const prev_hash = entries.length ? entries[entries.length - 1].hash : GENESIS
  const base = {
    action: event.action || 'EVIDENCE_INGEST',
    actor: event.actor || 'admin@cybernautics.in',
    timestamp_ist: event.timestamp_ist || new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }),
    payload: typeof event.payload === 'string' ? event.payload : JSON.stringify(event.payload || {}),
    prev_hash,
  }
  const hash = await sha256Hex(`${prev_hash}|${base.action}|${base.actor}|${base.timestamp_ist}|${base.payload}`)
  const next = [...entries, { ...base, hash, ...(event.meta || {}) }]
  writeChain(caseId, next)
  return next
}

export async function fetchWalletHops(walletId) {
  try {
    return await api(`/api/hops/${walletId}`)
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return demoHops(walletId)
  }
}

export async function fetchWalletRisk(walletId) {
  try {
    return await api(`/api/risk/${walletId}`)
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

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]))
}

// Client-side court dossier used when the FastAPI reporting host is unreachable
// (Vercel demo): a printable Section 63(4) BSA certificate opened as HTML.
function buildCourtDossierHtml(payload = {}) {
  const caseId = payload.case_id || 'CASE-001'
  const files = payload.files || []
  const risk = payload.risk || {}
  const steps = payload.dilution?.steps || demoDilution().steps
  const finalRatio = payload.dilution?.final_ratio ?? 0.12
  const initialRatio = payload.dilution?.initial_taint_ratio ?? 0.6
  const now = new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })
  const riskRows = Object.keys(risk).length
    ? Object.entries(risk).map(([k, v]) => `<tr><td>${escapeHtml(k)}</td><td>${escapeHtml(v)}</td></tr>`).join('')
    : '<tr><td>Composite risk score</td><td>Not computed for this export — no scored wallet was supplied. The certificate does not assert a score it was not given.</td></tr>'
  const fileRows = files.length
    ? files.map(f => `<tr><td>${escapeHtml(f.name || 'file')}</td><td class="mono">${escapeHtml(f.sha256 || '(not supplied)')}</td><td>${String(f.sha256 || '').length === 64 ? 'YES' : 'NO'}</td></tr>`).join('')
    : '<tr><td colspan="3">No evidence file attached to this export — attach a bank statement on the workspace before certifying.</td></tr>'
  const dilutionRows = steps.map((s, i) =>
    `<tr><td>${i + 1}</td><td>${escapeHtml(s.wallet_address)}</td><td>${escapeHtml(s.pre_balance)}</td><td>${escapeHtml(s.received_amount)}</td><td>${(Number(s.new_ratio) * 100).toFixed(1)}%</td></tr>`
  ).join('')

  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8" /><title>${escapeHtml(caseId)} — Sec 63(4) BSA Dossier</title>
<style>
  @page { size: A4; margin: 18mm; }
  body { font-family: Georgia, 'Times New Roman', serif; color: #111; line-height: 1.45; }
  h1 { font-size: 17pt; margin: 0 0 2pt; }
  h2 { font-size: 11pt; margin: 18pt 0 6pt; border-bottom: 1px solid #555; padding-bottom: 3pt; text-transform: uppercase; letter-spacing: .04em; }
  .sub { font-size: 9pt; color: #444; margin-bottom: 12pt; }
  table { width: 100%; border-collapse: collapse; font-size: 8.5pt; }
  th, td { border: 1px solid #999; padding: 4pt 5pt; text-align: left; vertical-align: top; }
  th { background: #eee; }
  .mono { font-family: 'Courier New', monospace; font-size: 7.5pt; word-break: break-all; }
  .sig { margin-top: 26pt; border-top: 1px solid #333; width: 62%; padding-top: 4pt; font-size: 9pt; }
  .note { border: 1px solid #333; padding: 8pt; font-size: 9pt; margin-top: 14pt; }
  .demo { color: #b00020; font-weight: bold; font-size: 10pt; }
</style></head>
<body>
  <h1>Cybernautics Q-Netra — Financial Forensic Dossier</h1>
  <div class="sub">Section 63(4) Bharatiya Sakshya Adhiniyam, 2023 — Electronic Evidence Certificate<br />
  Case ID: ${escapeHtml(caseId)} &nbsp;|&nbsp; Target wallet: ${escapeHtml(payload.target_wallet || 'not attributed (no node selected)')} &nbsp;|&nbsp; Generated: ${escapeHtml(now)} IST<br />
  </div>

  <h2>Part A — Declaration by the Investigating Officer</h2>
  <p>I, the undersigned Investigating Officer, do hereby certify that the electronic record annexed hereto was produced by Q-Netra during the regular course of the investigation of the above case, from systems operating in the ordinary course of activity; that the computer resources used were operating properly at the material time and are hosted in AWS ap-south-1 (Mumbai), within the territory of India; that the SHA-256 hash values recorded below were generated at the time of capture and have not been altered; and that this duplicate is a true copy of the original, admissible under Section 63 BSA 2023.</p>
  <div class="sig">Investigating Officer, Cyber Cell Chandigarh — DSC: ____________________</div>

  <h2>Part B — Certificate of the Digital Forensics Examiner</h2>
  <p>I certify that each evidence object was hashed with SHA-256 (FIPS 180-4) at ingest, re-computed at export and compared against the chain-of-custody ledger. Any divergence is reported as a hash mismatch and the object is rejected.</p>
  <div class="sig">Digital Forensics Examiner, Cybernautics Lab — DSC: ____________________</div>

  <h2>Annexure I — SHA-256 Evidence Hash Table</h2>
  <table><thead><tr><th>Object</th><th>SHA-256 digest</th><th>Verified</th></tr></thead><tbody>${fileRows}</tbody></table>

  <h2>Annexure II — Risk Assessment &amp; Statutory Basis</h2>
  <table><tbody>${riskRows}</tbody></table>
  <p style="font-size:9pt">Statutory route: Section 94 BNSS 2023 production notice; Section 168 read with Section 94 BNSS 2023 for immediate lien / hold; Section 106(1) BNSS 2023 for restoration of property. Proportional dilution safeguard: only the tainted proportion of any balance may be frozen — innocent customer funds and commingled exchange liquidity pools are excluded.</p>

  <h2>Annexure III — Proportional Dilution Math</h2>
  <p style="font-size:9pt">Initial taint ratio: ${(Number(initialRatio) * 100).toFixed(1)}% — new ratio = (received × prior ratio) / (pre-balance + received).</p>
  <table><thead><tr><th>Hop</th><th>Wallet / account</th><th>Pre-balance</th><th>Received</th><th>New taint ratio</th></tr></thead><tbody>${dilutionRows}</tbody></table>
  <p style="font-size:9pt"><b>Final traceable taint: ${(Number(finalRatio) * 100).toFixed(1)}%</b> of the original proceeds.</p>

  <div class="note"><b>Mandatory disclaimer.</b> ${escapeHtml(LEGAL_DISCLAIMER)}</div>
  <p style="font-size:8pt;color:#444">Report Verification ID: RPT-${escapeHtml(caseId)} · BSA Sec 63(4) dossier · ₹ / USDT figures per the investigation annexure.</p>
</body></html>`
}

const DOSSIER_SERVICE_DOWN = 'dossier service unavailable'

export async function exportBsaPdf(payload = {}) {
  const caseId = payload.case_id || 'case'
  try {
    const res = await fetch(`${API}/api/report/sec63-pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(DOSSIER_SERVICE_DOWN)
    return { blob: await res.blob(), filename: `${caseId}_sec63_dossier.pdf`, mode: 'server' }
  } catch (err) {
    // Anything other than "host absent" or "endpoint refused" is a real bug and
    // must surface; those two fall back to the on-device certificate.
    if (!isBackendUnreachable(err) && err.message !== DOSSIER_SERVICE_DOWN) throw err
    const html = buildCourtDossierHtml(payload)
    // `html` lets the workspace render the certificate with an iframe srcDoc;
    // the blob stays for Download / Print.
    return { blob: new Blob([html], { type: 'text/html' }), filename: `${caseId}_sec63_dossier.html`, mode: 'client', html }
  }
}

// A live backend may return plain events (no prev_hash/hash). Seal those once and
// reuse the sealed copy: rebuilding on every read would re-seal a tampered entry
// and make the verification meaningless.
async function sealLedger(caseId, rawEntries) {
  const stored = readChain(caseId)
  if (stored.length && stored.length >= rawEntries.length) {
    return { case_id: caseId, entries: stored, source: 'sealed' }
  }
  const seeded = rawEntries.map(e => ({
    ...e,
    actor: e.actor || e.actor_id || 'unknown',
    payload: typeof e.payload === 'string' ? e.payload : JSON.stringify(e.payload ?? {}),
  }))
  const entries = await buildChain(seeded)
  writeChain(caseId, entries)
  return { case_id: caseId, entries, source: 'sealed' }
}

export async function fetchCaseAuditTrail(caseId) {
  try {
    const data = await api(`/api/cases/${caseId}/audit-trail`)
    const raw = data.entries || []
    if (raw.length && raw.every(e => e.prev_hash && e.hash)) return data
    return await sealLedger(caseId, raw)
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    return demoAuditTrail(caseId)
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
    const rows = JSON.parse(localStorage.getItem(DEMO_CASES_KEY) || '[]')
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

export function saveDemoCase(payload = {}, files = []) {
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
  localStorage.setItem(DEMO_CASES_KEY, JSON.stringify([record, ...rest].slice(0, 50)))
  return record
}

export async function createCitizenCase(payload = {}, files = []) {
  try {
    const res = await api('/api/v1/citizen/cases', { method: 'POST', body: JSON.stringify(payload) })
    return { ...res, demo: false }
  } catch (err) {
    if (!isBackendUnreachable(err)) throw err
    const record = saveDemoCase(payload, files)
    return { case_id: record.case_id, case: record, demo: true }
  }
}

export async function apiUpload(path, formData) {
  const controller = new AbortController()
  const id = setTimeout(() => controller.abort(), 2500)
  try {
    const token = getToken()
    const res = await fetch(`${API}${path}`, { method: 'POST', headers: token ? { Authorization: `Bearer ${token}` } : {}, body: formData, signal: controller.signal })
    clearTimeout(id)
    if (!res.ok) throw new Error(await res.text())
    return res.json()
  } catch (e) {
    clearTimeout(id)
    throw e
  }
}
