// Linked SHA-256 chain for the chain-of-custody ledger.
//
// The server is the authority: every stored audit entry carries `prev_hash` and
// `payload_sha256`, and the digest covers the entry id, the case, the actor, the
// role, the source IP, the UTC time, the action and the details. Verification
// recomputes the digest in the browser and compares it with the stored one, so
// re-timing an entry or rewriting the actor is reported at the exact index.
//
// The string built here must match `backend/app/audit.py:audit_link` byte for
// byte, or the two sides would disagree about the same entry.

const GENESIS = '0'.repeat(64)

function toHex(buffer) {
  return Array.from(new Uint8Array(buffer)).map(b => b.toString(16).padStart(2, '0')).join('')
}

async function sha256Hex(text) {
  const data = new TextEncoder().encode(String(text))
  const digest = await crypto.subtle.digest('SHA-256', data)
  return toHex(digest)
}

function linkString(entry) {
  return [
    entry.prev_hash || '',
    entry.id || '',
    entry.case_id || '',
    entry.actor_id || '',
    entry.role || '',
    entry.client_ip || '',
    entry.timestamp_utc || '',
    entry.action || '',
    entry.details || '',
  ].join('|')
}

/** Builds a sealed chain from plain events (used by the offline demo only). */
export async function buildChain(events = []) {
  const sealed = []
  let prev = GENESIS
  for (const event of events) {
    const base = { ...event, prev_hash: prev }
    const payload_sha256 = await sha256Hex(linkString(base))
    sealed.push({ ...base, payload_sha256 })
    prev = payload_sha256
  }
  return sealed
}

/**
 * Recomputes every digest and every link. Returns the first failing index.
 *
 * A case view is a filtered slice of one global ledger, so two visible rows may
 * have rows of another case between them. The server therefore sends the
 * predecessor it computed for each row (`expected_prev_hash`); the browser
 * checks the row against that link, and checks the row's own digest.
 */
export async function verifyChain(entries = []) {
  let prev = GENESIS
  for (let i = 0; i < entries.length; i++) {
    const entry = entries[i] || {}
    const expectedPrev = typeof entry.expected_prev_hash === 'string' ? entry.expected_prev_hash : prev
    if (entry.prev_hash !== expectedPrev) return { ok: false, index: i, reason: 'prev_hash' }
    const expected = await sha256Hex(linkString(entry))
    if (expected !== entry.payload_sha256) return { ok: false, index: i, reason: 'digest' }
    prev = entry.payload_sha256
  }
  return { ok: true, count: entries.length }
}

const keyFor = caseId => `qnetra_ledger_${caseId}`

export function readChain(caseId) {
  if (typeof window === 'undefined' || !caseId) return []
  try {
    const raw = window.sessionStorage.getItem(keyFor(caseId))
    const rows = raw ? JSON.parse(raw) : []
    return Array.isArray(rows) ? rows : []
  } catch {
    return []
  }
}

export function writeChain(caseId, entries) {
  if (typeof window === 'undefined' || !caseId) return
  try {
    window.sessionStorage.setItem(keyFor(caseId), JSON.stringify(entries.slice(-200)))
  } catch {}
}
