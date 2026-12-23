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
    new Response(JSON.stringify({ access_token: 'token-1', role: 'Lead Investigator' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  )
}

describe('demo-login route', () => {
  beforeEach(() => {
    vi.stubEnv('DEMO_ADMIN_PASSWORD', 'test-demo-password')
    vi.stubEnv('API_URL', 'http://api.test')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  // A good upstream answer is passed back and the fetch carries a timeout signal.
  it('returns the token and bounds the upstream fetch', async () => {
    const fetchMock = okFetch()
    vi.stubGlobal('fetch', fetchMock)
    const res = await POST(request('admin@cybernautics.in'))
    expect(res.status).toBe(200)
    expect((await res.json()).access_token).toBe('token-1')
    const options = fetchMock.mock.calls[0][1]
    expect(options.signal).toBeInstanceOf(AbortSignal)
  })

  // A timed-out upstream fetch becomes a clear 504 response.
  it('returns 504 when the upstream fetch times out', async () => {
    /** @type {Error & { name: string }} */
    const timeout = new Error('The operation was aborted due to timeout')
    timeout.name = 'TimeoutError'
    vi.stubGlobal('fetch', vi.fn(async () => { throw timeout }))
    const res = await POST(request('admin@cybernautics.in'))
    expect(res.status).toBe(504)
    expect((await res.json()).detail).toContain('timed out')
  })

  // N-02: production without explicit demo mode refuses before any API call.
  it('blocks demo sign-in in production when demo mode is not enabled', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '')
    const fetchMock = okFetch()
    vi.stubGlobal('fetch', fetchMock)
    const res = await POST(request('admin@cybernautics.in'))
    expect(res.status).toBe(403)
    expect((await res.json()).detail).toContain('disabled')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  // N-02: explicit demo mode keeps production working for a controlled demo.
  it('allows demo sign-in in production when DEMO_LOGIN_ENABLED is set', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '1')
    vi.stubGlobal('fetch', okFetch())
    const res = await POST(request('admin@cybernautics.in'))
    expect(res.status).toBe(200)
  })

  // The login page asks first, so it hides demo buttons in production.
  it('reports disabled in production when demo mode is not enabled', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '')
    const res = GET()
    expect(res.status).toBe(200)
    expect((await res.json()).enabled).toBe(false)
  })

  // A sandbox deployment reports enabled so the login page can show the block.
  it('reports enabled when DEMO_LOGIN_ENABLED is set', async () => {
    vi.stubEnv('NODE_ENV', 'production')
    vi.stubEnv('DEMO_LOGIN_ENABLED', '1')
    const res = GET()
    expect(res.status).toBe(200)
    expect((await res.json()).enabled).toBe(true)
  })

  // N-02: repeated demo calls from one address are rate limited.
  it('returns 429 after the per-address demo limit', async () => {
    vi.resetModules()
    const fresh = await import('../app/api/demo-login/route')
    vi.stubGlobal('fetch', okFetch())
    for (let i = 0; i < 10; i += 1) {
      const ok = await fresh.POST(request('admin@cybernautics.in'))
      expect(ok.status).toBe(200)
    }
    const limited = await fresh.POST(request('admin@cybernautics.in'))
    expect(limited.status).toBe(429)
    expect((await limited.json()).detail).toContain('Too many')
  })
})
