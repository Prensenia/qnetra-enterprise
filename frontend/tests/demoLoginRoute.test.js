// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { POST } from '../app/api/demo-login/route'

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

describe('demo-login route', () => {
  beforeEach(() => {
    vi.stubEnv('DEMO_ADMIN_PASSWORD', 'test-demo-password')
    vi.stubEnv('API_URL', 'http://api.test')
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
  })

  // A good upstream answer is passed back and the fetch carries a timeout signal.
  it('returns the token and bounds the upstream fetch', async () => {
    const fetchMock = vi.fn(async (/** @type {string} */ _url, /** @type {RequestInit} */ _options) =>
      new Response(JSON.stringify({ access_token: 'token-1', role: 'Lead Investigator' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    )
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
})
