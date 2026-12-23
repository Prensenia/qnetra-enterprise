import { NextResponse } from 'next/server'
import { clientIp } from '../../../lib/net'

// Demo sign-in goes through the API's own demo route. That route allows only
// mock demo accounts, never real staff/admin accounts, and reads the runtime
// demo switch from the database, so no Render env change is needed.
export const dynamic = 'force-dynamic'

// The demo login waits at most this long for the API so a hung server cannot
// hold the request open. A free-tier cold start can take about 50 seconds.
const DEMO_LOGIN_TIMEOUT_MS = 90000

// Rate limit per address, since the demo route still mints a real token.
const DEMO_LOGINS_PER_WINDOW = 10
const DEMO_WINDOW_MS = 60000
const MAX_DEMO_KEYS = 1000
/** @type {Map<string, number[]>} */
const demoHits = new Map()

/** Count one demo call for an address; drop only expired slots, never a live one. @param {string} address */
function allowDemoCall(address) {
  const now = Date.now()
  const recent = (demoHits.get(address) || []).filter(t => now - t < DEMO_WINDOW_MS)
  if (recent.length >= DEMO_LOGINS_PER_WINDOW) {
    demoHits.set(address, recent)
    return false
  }
  if (!demoHits.has(address) && demoHits.size >= MAX_DEMO_KEYS) {
    for (const [key, hits] of demoHits) {
      if (!hits.length || now - hits[hits.length - 1] >= DEMO_WINDOW_MS) demoHits.delete(key)
    }
    if (demoHits.size >= MAX_DEMO_KEYS) return false
  }
  recent.push(now)
  demoHits.set(address, recent)
  return true
}

/** The configured API base, without a trailing slash. @returns {string} */
function apiBase() {
  return (process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || '').replace(/\/$/, '')
}

/** Ask the API for the runtime demo switch; any failure means off. @returns {Promise<boolean>} */
async function runtimeDemoEnabled() {
  const base = apiBase()
  if (!base) return false
  try {
    const res = await fetch(`${base}/api/v1/auth/demo-mode`, {
      method: 'GET',
      signal: AbortSignal.timeout(DEMO_LOGIN_TIMEOUT_MS),
    })
    if (!res.ok) return false
    const data = await res.json()
    return Boolean(data && data.enabled)
  } catch {
    return false
  }
}

/** Say whether demo sign-in is on, so the login page can show or hide demo accounts.
 * @returns {Promise<Response>} */
export async function GET() {
  const envOn = process.env.DEMO_LOGIN_ENABLED === '1' || process.env.NODE_ENV !== 'production'
  const enabled = envOn ? true : await runtimeDemoEnabled()
  return NextResponse.json({ enabled })
}

/** Demo sign-in handler: forwards the demo email to the API and keeps the bounded timeout.
 * @param {Request} request */
export async function POST(request) {
  if (!allowDemoCall(clientIp(request))) {
    return NextResponse.json({ detail: 'Too many demo sign-in attempts. Try again shortly.' }, { status: 429 })
  }
  /** @type {{ email?: string }} */
  let body = {}
  try {
    body = await request.json()
  } catch {
    body = {}
  }
  const email = String(body.email || '').trim().toLowerCase()
  if (!email || email.length > 254) {
    return NextResponse.json({ detail: 'Enter a demo account email.' }, { status: 400 })
  }
  const base = apiBase()
  if (!base) {
    return NextResponse.json({ detail: 'API_URL is not set for demo sign-in.' }, { status: 503 })
  }
  try {
    const res = await fetch(`${base}/api/v1/auth/demo-login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
      signal: AbortSignal.timeout(DEMO_LOGIN_TIMEOUT_MS),
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) {
      return NextResponse.json({ detail: data.detail || 'Demo sign-in failed' }, { status: res.status })
    }
    return NextResponse.json(data)
  } catch (err) {
    const timedOut = err instanceof Error && (err.name === 'TimeoutError' || err.name === 'AbortError')
    if (timedOut) {
      return NextResponse.json({ detail: 'Demo sign-in timed out waiting for the API server.' }, { status: 504 })
    }
    return NextResponse.json({ detail: 'Server not reachable for demo sign-in.' }, { status: 502 })
  }
}
