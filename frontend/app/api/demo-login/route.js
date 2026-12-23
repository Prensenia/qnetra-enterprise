import { NextResponse } from 'next/server'
import { clientIp } from '../../../lib/net'

// Demo sign-in runs on the server so seeded passwords never enter the browser
// bundle. Operators set DEMO_*_PASSWORD (or the backend SEED_*_PASSWORD) here.
/** @type {Record<string, string[]>} */
const DEMO_ACCOUNTS = {
  'admin@cybernautics.in': ['DEMO_ADMIN_PASSWORD', 'SEED_ADMIN_PASSWORD'],
  'auditor@cybernautics.in': ['DEMO_AUDITOR_PASSWORD', 'SEED_AUDITOR_PASSWORD'],
  'victim.demo@citizen.in': ['DEMO_CITIZEN_PASSWORD', 'SEED_CITIZEN_PASSWORD'],
}

// The demo login waits at most this long for the API so a hung server cannot
// hold the request open. A free-tier cold start can take about 50 seconds.
const DEMO_LOGIN_TIMEOUT_MS = 90000

// N-02: this route hands out a staff token to an anonymous caller, so it is off
// in production unless an operator turns explicit demo mode on. It is also rate
// limited per address, since a demo password is still a real password.
const DEMO_LOGIN_ENABLED = 'DEMO_LOGIN_ENABLED'
const DEMO_LOGINS_PER_WINDOW = 10
const DEMO_WINDOW_MS = 60000
const MAX_DEMO_KEYS = 1000
/** @type {Map<string, number[]>} */
const demoHits = new Map()

/** Say whether this deployment allows demo sign-in at all. */
function demoLoginAllowed() {
  return process.env[DEMO_LOGIN_ENABLED] === '1' || process.env.NODE_ENV !== 'production'
}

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

/** @param {string} email @returns {string} */
function passwordFor(email) {
  const names = DEMO_ACCOUNTS[email]
  if (!names) return ''
  for (const name of names) {
    const value = process.env[name]
    if (value) return value
  }
  return ''
}

/** Say whether demo sign-in is on, so the login page hides controls that would fail.
 * @returns {Response} */
export function GET() {
  return NextResponse.json({ enabled: demoLoginAllowed() })
}

/** Demo sign-in handler: reads the server-side password and posts to the API with a bounded timeout.
 * @param {Request} request */
export async function POST(request) {
  if (!demoLoginAllowed()) {
    return NextResponse.json({ detail: 'Demo sign-in is disabled in production.' }, { status: 403 })
  }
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
  const password = passwordFor(email)
  if (!password) {
    return NextResponse.json(
      { detail: 'Demo sign-in is not configured on this server. Enter the account password.' },
      { status: 503 }
    )
  }
  const base = process.env.API_URL || process.env.NEXT_PUBLIC_API_URL
  if (!base) {
    return NextResponse.json({ detail: 'API_URL is not set for demo sign-in.' }, { status: 503 })
  }
  try {
    const res = await fetch(`${base.replace(/\/$/, '')}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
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
