import { describe, expect, it } from 'vitest'

import { api, errorDetail, isBackendUnreachable } from '../lib/api.js'

describe('isBackendUnreachable', () => {
  it('treats an aborted request and a network TypeError as unreachable', () => {
    const aborted = new Error('aborted')
    aborted.name = 'AbortError'
    expect(isBackendUnreachable(aborted)).toBe(true)
    expect(isBackendUnreachable(new TypeError('Failed to fetch'))).toBe(true)
  })

  it('does not treat an HTTP error as unreachable', () => {
    const httpError = /** @type {Error & { status?: number }} */ (new Error('HTTP 500'))
    httpError.status = 500
    expect(isBackendUnreachable(httpError)).toBe(false)
    expect(isBackendUnreachable(null)).toBe(false)
  })
})

describe('errorDetail', () => {
  it('shows the FastAPI detail text instead of raw JSON', () => {
    expect(errorDetail('{"detail":"The stored evidence file is missing"}', 409)).toBe('The stored evidence file is missing')
    expect(errorDetail('plain text', 400)).toBe('plain text')
    expect(errorDetail('', 503)).toBe('HTTP 503')
  })

  // A 422 validation body is an array of {loc, msg}; join it into readable text.
  it('turns a validation error array into a readable sentence', () => {
    const body = JSON.stringify({
      detail: [
        { loc: ['body', 'email'], msg: 'Field required' },
        { loc: ['body', 'amount_inr'], msg: 'Input should be greater than or equal to 0' },
      ],
    })
    expect(errorDetail(body, 422)).toBe('email: Field required; amount_inr: Input should be greater than or equal to 0')
  })
})

describe('api client base URL', () => {
  it('fails with a clear message when NEXT_PUBLIC_API_URL is not set', async () => {
    if (process.env.NEXT_PUBLIC_API_URL) return
    await expect(api('/api/v1/cases')).rejects.toThrow('NEXT_PUBLIC_API_URL is not set')
  })
})
