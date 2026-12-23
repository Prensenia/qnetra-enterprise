import { afterEach, describe, expect, it, vi } from 'vitest'

/**
 * Minimal request stand-in: clientIp reads only the X-Forwarded-For header.
 * @param {string} forwarded
 * @returns {Request}
 */
function requestWith(forwarded) {
  const request = {
    headers: {
      /** @param {string} name */
      get(name) {
        return name.toLowerCase() === 'x-forwarded-for' ? forwarded : null
      },
    },
  }
  return /** @type {Request} */ (/** @type {unknown} */ (request))
}

afterEach(() => {
  vi.resetModules()
  delete process.env.TRUSTED_PROXY_CIDRS
})

describe('clientIp behind a trusted proxy', () => {
  it('uses the right-most hop that is not a trusted proxy', async () => {
    const { clientIp } = await import('../lib/net.js')
    // A caller-supplied left value must not decide the rate-limit key.
    expect(clientIp(requestWith('1.1.1.1, 198.51.100.4'))).toBe('198.51.100.4')
  })

  it('skips a trusted proxy hop on the right', async () => {
    const { clientIp } = await import('../lib/net.js')
    expect(clientIp(requestWith('198.51.100.4, 127.0.0.1'))).toBe('198.51.100.4')
  })

  it('returns unknown when every hop is trusted or invalid', async () => {
    const { clientIp } = await import('../lib/net.js')
    expect(clientIp(requestWith('127.0.0.1, ::1'))).toBe('unknown')
    expect(clientIp(requestWith('not-an-ip'))).toBe('unknown')
  })

  it('reads trusted proxy networks from TRUSTED_PROXY_CIDRS', async () => {
    process.env.TRUSTED_PROXY_CIDRS = '10.0.0.0/8,127.0.0.1/32'
    vi.resetModules()
    const { clientIp } = await import('../lib/net.js')
    expect(clientIp(requestWith('198.51.100.7, 10.1.2.3, 10.4.5.6'))).toBe('198.51.100.7')
  })
})
