// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { GET, POST } from '../app/api/demo-login/route'

// Exercise the demo-login route handler with a stubbed fetch and environment.
/** Build a demo-login request for the route tests.
 * @param {string} email */
function request(email) {
  return new Request('http://localhost/api/demo-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  })
}

/** A fetch stub that answers a demo login successfully. */
function okFetch() {
  return vi.fn(async (/** @type {string} */ _url, /** @type {RequestInit} */ _options) =>
    new Response(JSON.stringify({ access_token: 'token-1', role: 'Demo Officer' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  )
}

describe('demo-login route', () => {
  beforeEach(() => {
    vi.stubEnv('API_URL', 'http://api.test')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  // The route forwards the email only to the API demo route with a timeout signal.
  it('forwards the email to the API demo route and bounds the fetch', async () => {
    const fetchMock = okFetch()
    vi.stubGlobal('fetch', fetchMock)
    const res = await POST(request('demo.officer@demo.qnetra.in'))
    expect(res.status).toBe(200)
    expect((await res.json()).access_token).toBe('token-1')
    const [url, options] = fetchMock.mock.calls[0]
    expect(String(url)).toBe('http://api.test/api/v1/auth/demo-login')
    expect(JSON.parse(String(options.body))).toEqual({ email: 'demo.officer@demo.qnetra.in' })
    expect(options.signal).toBeInstanceOf(AbortSignal)
  })

  // A timed-out upstream fetch becomes a clear 504 response.
  it('returns 504 when the upstream fetch times out', async () => {
    /** @type {Error & { name: string }} */
    const timeout = new Error('The operation was aborted due to timeout')
    timeout.name = 'TimeoutError'
    vi.stubGlobal('fetch', vi.fn(async () => { throw timeout }))
    const res = await POST(request('demo.officer@demo.qnetra.in'))
    expect(res.status).toBe(504)
    expect((await res.json()).detail).toContain('timed out')
  })

  // A refusal from the API (disabled mode or non-demo account) passes through.
  it('passes through the API refusal for a non-demo account', async () => {
    vi.stubGlobal('fetch', vi.fn(async () =>
      new Response(JSON.stringify({ detail: 'Demo sign-in accepts demo accounts only.' }), {
        status: 403,
        headers: { 'Content-Type': 'application/json' },
      })
    ))
    const res = await POST(request('admin@cybernautics.in'))
    expect(res.status).toBe(403)
    expect((await res.json()).detail).toContain('demo accounts only')
  })

  // An empty email never reaches the API.
  it('rejects an empty email before the API call', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const res = await POST(request(''))
    expect(res.status).toBe(400)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  // In production the GET reads the runtime switch from the API.
  it('reports enabled from the runtime switch', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '')
    vi.stubGlobal('fetch', vi.fn(async () =>
      new Response(JSON.stringify({ enabled: true }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    ))
    const res = await GET()
    expect(res.status).toBe(200)
    expect((await res.json()).enabled).toBe(true)
  })

  // A deployment that turned demo mode off reports disabled.
  it('reports disabled when the runtime switch is off', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '')
    vi.stubGlobal('fetch', vi.fn(async () =>
      new Response(JSON.stringify({ enabled: false }), { status: 200, headers: { 'Content-Type': 'application/json' } })
    ))
    const res = await GET()
    expect(res.status).toBe(200)
    expect((await res.json()).enabled).toBe(false)
  })

  // The old env flag still reports enabled in production without an API call.
  it('reports enabled when DEMO_LOGIN_ENABLED is set', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '1')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const res = await GET()
    expect(res.status).toBe(200)
    expect((await res.json()).enabled).toBe(true)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  // Repeated demo calls from one address are rate limited.
  it('returns 429 after the per-address demo limit', async () => {
    vi.resetModules()
    const fresh = await import('../app/api/demo-login/route')
    vi.stubGlobal('fetch', okFetch())
    for (let i = 0; i < 10; i += 1) {
      const ok = await fresh.POST(request('victim.demo@citizen.in'))
      expect(ok.status).toBe(200)
    }
    const limited = await fresh.POST(request('victim.demo@citizen.in'))
    expect(limited.status).toBe(429)
    expect((await limited.json()).detail).toContain('Too many')
  })
})
