import { describe, expect, it } from 'vitest'

import { api, isBackendUnreachable } from '../lib/api.js'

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

describe('api client base URL', () => {
  it('fails with a clear message when NEXT_PUBLIC_API_URL is not set', async () => {
    if (process.env.NEXT_PUBLIC_API_URL) return
    await expect(api('/api/v1/cases')).rejects.toThrow('NEXT_PUBLIC_API_URL is not set')
  })
})
