// Linked SHA-256 chain for the chain-of-custody ledger.
//
// Each entry commits to the one before it:
//   hash = SHA-256(`${prev_hash}|${action}|${actor}|${timestamp_ist}|${payload}`)
// with prev_hash = 64 zeros for the first entry. Verification recomputes every
// digest in the browser and checks each link, so editing any stored field — or
// reordering entries — breaks the chain and is reported at the exact index.
//
// The previous version compared client_sha256 with server_sha256 from the same
// object, which can never fail. That looked like verification and proved nothing.

export const GENESIS = '0'.repeat(64)

function toHex(buffer) {
  return Array.from(new Uint8Array(buffer)).map(b => b.toString(16).padStart(2, '0')).join('')
}

export async function sha256Hex(text) {
  const data = new TextEncoder().encode(String(text))
  const digest = await crypto.subtle.digest('SHA-256', data)
  return toHex(digest)
}

export function linkString(entry) {
  return `${entry.prev_hash}|${entry.action}|${entry.actor}|${entry.timestamp_ist}|${entry.payload}`
}

/** Builds a sealed chain from plain events (no hashes yet). */
export async function buildChain(events = []) {
  const sealed = []
  let prev = GENESIS
  for (const event of events) {
    const base = {
      ...event,
      payload: typeof event.payload === 'string' ? event.payload : JSON.stringify(event.payload ?? {}),
      prev_hash: prev,
    }
    const hash = await sha256Hex(linkString(base))
    sealed.push({ ...base, hash })
    prev = hash
  }
  return sealed
}

/** Recomputes every digest and every link. Returns the first failing index. */
export async function verifyChain(entries = []) {
  let prev = GENESIS
  for (let i = 0; i < entries.length; i++) {
    const entry = entries[i] || {}
    if (entry.prev_hash !== prev) return { ok: false, index: i, reason: 'prev_hash' }
    const expected = await sha256Hex(linkString(entry))
    if (expected !== entry.hash) return { ok: false, index: i, reason: 'digest' }
    prev = entry.hash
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
