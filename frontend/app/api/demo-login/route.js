import { NextResponse } from 'next/server'

// Demo sign-in runs on the server so seeded passwords never enter the browser
// bundle. Operators set DEMO_*_PASSWORD (or the backend SEED_*_PASSWORD) here.
/** @type {Record<string, string[]>} */
const DEMO_ACCOUNTS = {
  'admin@cybernautics.in': ['DEMO_ADMIN_PASSWORD', 'SEED_ADMIN_PASSWORD'],
  'auditor@cybernautics.in': ['DEMO_AUDITOR_PASSWORD', 'SEED_AUDITOR_PASSWORD'],
  'victim.demo@citizen.in': ['DEMO_CITIZEN_PASSWORD', 'SEED_CITIZEN_PASSWORD'],
}

// The demo login waits at most this long for the API so a hung server cannot
// hold the request open.
const DEMO_LOGIN_TIMEOUT_MS = 10000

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

/** Demo sign-in handler: reads the server-side password and posts to the API with a bounded timeout.
 * @param {Request} request */
export async function POST(request) {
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
