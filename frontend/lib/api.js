import { clearSession, sessionGet } from './session'

// The API URL comes from the build environment only. There is no laptop default:
// a bundle without it refuses the call instead of silently talking to nothing.
const API = process.env.NEXT_PUBLIC_API_URL || ''

// Fail before a fetch when the build has no API URL, so the message names the
// real problem instead of showing a browser network error.
function requireApi() {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set. Configure it before building the app.')
  return API
}

// A PDF build, a large CSV parse or a cold start legitimately takes longer than a
// dashboard read. One 2.5s budget for every call aborted valid work and then
// substituted demo data, so the budgets are explicit.
const DEFAULT_TIMEOUT_MS = 10000
const LONG_TIMEOUT_MS = 30000
// A free-tier backend cold start can take about 50 seconds, so sign-in waits
// longer than the default budget instead of aborting as unreachable.
export const LOGIN_TIMEOUT_MS = 90000

const getToken = () => (typeof window !== 'undefined' ? sessionGet('qnetra_token') : null)

// FastAPI puts the human message in a JSON `detail` field. Show that text so a
// 409 or a header mismatch does not reach the screen as raw JSON.
/** @param {string} body @param {number} status @returns {string} */
export function errorDetail(body, status) {
  try {
    const parsed = JSON.parse(body)
    if (parsed && typeof parsed.detail === 'string' && parsed.detail.trim()) return parsed.detail
    // FastAPI validation errors arrive as an array of {loc, msg}. Join them into
    // a sentence the user can act on instead of showing raw JSON on the form.
    if (parsed && Array.isArray(parsed.detail) && parsed.detail.length) {
      /** @type {Array<{ loc?: unknown[], msg?: string }>} */
      const items = parsed.detail
      const parts = items.map(item => {
        const loc = Array.isArray(item?.loc) ? item.loc.filter((/** @type {unknown} */ field) => field !== 'body').join('.') : ''
        return `${loc ? `${loc}: ` : ''}${String(item?.msg || 'invalid value')}`
      })
      return parts.join('; ')
    }
  } catch {}
  return body || `HTTP ${status}`
}

// True only when the backend could not be reached at all (API host down,
// request aborted/timed out) — not for 4xx/5xx responses.
/** @param {unknown} err @returns {boolean} */
export function isBackendUnreachable(err) {
  if (!err) return false
  /** @type {{ name?: string, message?: string }} */
  const e = err instanceof Error ? err : typeof err === 'object' ? /** @type {{ name?: string, message?: string }} */ (err) : { message: String(err) }
  if (e.name === 'AbortError') return true
  if (err instanceof TypeError) return true
  return /failed to fetch|networkerror|network error|load failed|fetch failed|timed? ?out|aborted|econnrefused/i.test(String(e.message || err))
}

// Tells the shell that a real backend answered, so the "sandbox" chip is derived
// from observed behaviour instead of being on forever.
function markBackendLive() {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('qnetra:backend-live'))
}

/**
 * @param {string} path
 * @param {RequestInit & { timeoutMs?: number }} [options]
 */
async function tryFetch(path, options) {
  const controller = new AbortController()
  const { timeoutMs, ...rest } = options || {}
  const id = setTimeout(() => controller.abort(), Number(timeoutMs) || DEFAULT_TIMEOUT_MS)
  try {
    const token = getToken()
    const headerRecord = /** @type {Record<string, string>} */ (rest.headers || {})
    const headers = { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headerRecord }
    const res = await fetch(`${requireApi()}${path}`, { ...rest, headers, signal: controller.signal })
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
      const error = /** @type {Error & { status?: number }} */ (new Error(errorDetail(body, res.status)))
      error.status = res.status
      throw error
    }
    const data = await res.json()
    markBackendLive()
    return data
  } catch (e) {
    clearTimeout(id)
    // A real call that could not reach the server is the only reason the shell
    // may show the sandbox label on a live deployment.
    if (isBackendUnreachable(e) && typeof window !== 'undefined') window.dispatchEvent(new Event('qnetra:backend-unreachable'))
    throw e
  }
}

// Every network failure reaches the caller as an error. There is no client-side
// stand-in case, graph or ledger: a caller that cannot reach the server shows an
// error with a retry, because a made-up record is worse than no record.
/** @param {string} path @param {RequestInit & { timeoutMs?: number }} [options] */
export async function api(path, options = {}) {
  return tryFetch(path, options)
}

/** @param {string} walletId */
export async function fetchWalletHops(walletId) {
  return api(`/api/hops/${encodeURIComponent(walletId)}`)
}

/** @param {string} walletId */
export async function fetchWalletRisk(walletId) {
  return api(`/api/risk/${encodeURIComponent(walletId)}`)
}

/** @param {string} caseId */
export async function fetchCasePersons(caseId) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/persons`)
}

/** @param {string} caseId */
export async function fetchCaseCashoutHops(caseId) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/cashout-hops`)
}

// Person record writes: the server checks the role, the field lengths and every
// graph link, so the form sends plain JSON and shows the server message on error.
/** @param {string} caseId @param {Record<string, unknown>} payload */
export async function createCasePerson(caseId, payload) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/persons`, { method: 'POST', body: JSON.stringify(payload) })
}

/** @param {string} caseId @param {string} personId @param {Record<string, unknown>} payload */
export async function updateCasePerson(caseId, personId, payload) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/persons/${encodeURIComponent(personId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

/** @param {string} caseId @param {string} personId */
export async function deleteCasePerson(caseId, personId) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/persons/${encodeURIComponent(personId)}`, { method: 'DELETE' })
}

// Cash-out hop writes: same shape as the person helpers, one function per method.
/** @param {string} caseId @param {Record<string, unknown>} payload */
export async function createCaseCashoutHop(caseId, payload) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/cashout-hops`, { method: 'POST', body: JSON.stringify(payload) })
}

/** @param {string} caseId @param {string} hopId @param {Record<string, unknown>} payload */
export async function updateCaseCashoutHop(caseId, hopId, payload) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/cashout-hops/${encodeURIComponent(hopId)}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

/** @param {string} caseId @param {string} hopId */
export async function deleteCaseCashoutHop(caseId, hopId) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/cashout-hops/${encodeURIComponent(hopId)}`, { method: 'DELETE' })
}

// Server-computed graph intelligence for one case: clusters, centrality, choke
// point, shortest cash-out path and patterns, all from the stored case graph.
/** @param {string} caseId */
export async function fetchGraphAnalytics(caseId) {
  return api(`/api/v1/cases/${encodeURIComponent(caseId)}/graph/analytics`)
}

// Deterministic pre-analysis for the expert (patterns, risk reasons, cross-case
// overlaps and next action). The server labels its engine; no model is called.
/** @param {string} caseId */
export async function fetchAgentAnalysis(caseId) {
  return api(`/api/v1/officer/ai-agent/${encodeURIComponent(caseId)}`, { method: 'POST', body: JSON.stringify({ question: '' }) })
}

// Keyless on-chain transfers for one address (public Ethereum/TRON sources).
/** @param {string} address @param {string} chain @param {number} limit */
export async function fetchOnchainTransfers(address, chain = 'ethereum', limit = 10) {
  return api(`/api/v1/onchain/address/${encodeURIComponent(address)}/transfers?chain=${encodeURIComponent(chain)}&limit=${limit}`, { timeoutMs: LONG_TIMEOUT_MS })
}

/** @param {unknown} payload */
export async function calculateDilution(payload) {
  return api('/api/dilution/calculate', { method: 'POST', body: JSON.stringify(payload) })
}

/** @param {unknown} payload */
export async function correlateP2P(payload) {
  return api('/api/v1/correlate/p2p', { method: 'POST', body: JSON.stringify(payload), timeoutMs: LONG_TIMEOUT_MS })
}

// The Section 63(4) dossier is produced by the server, from the evidence rows it
// holds. There is no browser-made certificate: a fabricated court document is
// worse than an error message, so a failure here is reported and nothing is
// downloaded.
/** @param {{ case_id?: string } & Record<string, unknown>} [payload] */
export async function exportBsaPdf(payload = {}) {
  const caseId = payload.case_id || 'case'
  const token = getToken()
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), LONG_TIMEOUT_MS)
  try {
    const res = await fetch(`${requireApi()}/api/report/sec63-pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(payload),
      signal: controller.signal,
    })
    if (!res.ok) {
      const body = await res.text()
      const error = /** @type {Error & { status?: number }} */ (new Error(errorDetail(body, res.status)))
      error.status = res.status
      throw error
    }
    markBackendLive()
    return { blob: await res.blob(), filename: `${caseId}_sec63_dossier.pdf` }
  } finally {
    clearTimeout(timer)
  }
}

// Pull one stored exhibit through the staff route; the server re-hashes the
// bytes and refuses a mismatch, so the screen shows that error instead of a file.
/** @param {string} caseId @param {string} evidenceId */
export async function downloadEvidence(caseId, evidenceId) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), LONG_TIMEOUT_MS)
  try {
    const token = getToken()
    const res = await fetch(`${requireApi()}/api/v1/cases/${encodeURIComponent(caseId)}/evidence/${encodeURIComponent(evidenceId)}/download`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      signal: controller.signal,
    })
    if (!res.ok) {
      const body = await res.text()
      const error = /** @type {Error & { status?: number }} */ (new Error(errorDetail(body, res.status)))
      error.status = res.status
      throw error
    }
    markBackendLive()
    return res.blob()
  } finally {
    clearTimeout(timer)
  }
}

// Ask the server whether demo sign-in is on; any failure means off, so a login
// page never shows buttons that are sure to return 403.
/** @returns {Promise<boolean>} */
export async function demoLoginEnabled() {
  try {
    const res = await fetch('/api/demo-login', { method: 'GET', cache: 'no-store' })
    if (!res.ok) return false
    const data = await res.json()
    return Boolean(data && data.enabled)
  } catch {
    return false
  }
}

// Demo sign-in goes through the Next server route so seeded passwords stay on
// the server and never enter the browser bundle.
/** @param {string} email */
export async function demoLogin(email) {
  const res = await fetch('/api/demo-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  })
  if (!res.ok) {
    const body = await res.text()
    const error = /** @type {Error & { status?: number }} */ (new Error(errorDetail(body, res.status)))
    error.status = res.status
    throw error
  }
  return res.json()
}

/** @param {string} caseId */
export async function fetchCaseAuditTrail(caseId) {
  const data = await api(`/api/v1/cases/${encodeURIComponent(caseId)}/audit-trail`)
  return {
    case_id: caseId,
    entries: data.entries || [],
    evidence: data.evidence || [],
    // P16-F02: the badge uses the server verdict, which includes the anchor
    // table and the keyed digest check, not a browser comparison of two links.
    chain: {
      verified: Boolean(data.chain_verified),
      first_bad_index: data.chain_first_bad_index ?? null,
      legacy_rows: data.chain_legacy_rows ?? 0,
      anchors_verified: Boolean(data.anchors_verified),
      anchors_checked: data.anchors_checked ?? 0,
    },
    server_chain: Array.isArray(data.entries),
  }
}

// Multipart upload (evidence, CSV batch). Kept next to `api` so every request
// carries the same token, base URL and timeout.
/** @param {string} path @param {FormData} formData */
export async function uploadForm(path, formData) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), LONG_TIMEOUT_MS)
  try {
    const token = getToken()
    const res = await fetch(`${requireApi()}${path}`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: formData,
      signal: controller.signal,
    })
    if (!res.ok) {
      const body = await res.text()
      const error = /** @type {Error & { status?: number }} */ (new Error(errorDetail(body, res.status)))
      error.status = res.status
      throw error
    }
    markBackendLive()
    return res.json()
  } finally {
    clearTimeout(timer)
  }
}

/** @param {string} caseId @param {string} [receiptToken] */
export async function fetchCitizenCase(caseId, receiptToken = '') {
  // A visitor who filed without an account has no token to present, so the case
  // is opened with the receipt token issued with the case id.
  const query = receiptToken ? `?receipt_token=${encodeURIComponent(receiptToken)}` : ''
  return api(`/api/v1/citizen/cases/${encodeURIComponent(caseId)}${query}`)
}

/** @param {Record<string, unknown>} [payload] */
export async function createCitizenCase(payload = {}) {
  const res = await api('/api/v1/citizen/cases', { method: 'POST', body: JSON.stringify(payload), timeoutMs: LONG_TIMEOUT_MS })
  return { ...res, demo: false }
}
