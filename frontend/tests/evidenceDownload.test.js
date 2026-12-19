import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

// The helper reads the tab token from sessionStorage; a one-key stand-in is enough.
/** @returns {{ getItem: (key: string) => string | null }} */
function tokenStorage() {
  const store = new Map([['qnetra_token', 'tok']])
  return { getItem: key => store.get(key) ?? null }
}

describe('downloadEvidence', () => {
  beforeEach(() => {
    vi.resetModules()
    process.env.NEXT_PUBLIC_API_URL = 'http://api.test'
    Object.defineProperty(globalThis, 'window', {
      value: { sessionStorage: tokenStorage(), dispatchEvent: vi.fn() },
      configurable: true,
    })
  })

  afterEach(() => {
    delete process.env.NEXT_PUBLIC_API_URL
    Reflect.deleteProperty(globalThis, 'window')
    vi.unstubAllGlobals()
  })

  it('calls the staff download route with the bearer token and returns the bytes', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('abc', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const { downloadEvidence } = await import('../lib/api.js')
    const blob = await downloadEvidence('CYB-1', 'ev-1')
    expect(await blob.text()).toBe('abc')
    expect(fetchMock).toHaveBeenCalledWith(
      'http://api.test/api/v1/cases/CYB-1/evidence/ev-1/download',
      expect.objectContaining({ headers: { Authorization: 'Bearer tok' } })
    )
  })

  it('shows the server detail and status when the bytes fail the re-hash', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: 'blob missing' }), { status: 409 })))
    const { downloadEvidence } = await import('../lib/api.js')
    await expect(downloadEvidence('CYB-1', 'ev-1')).rejects.toMatchObject({ message: 'blob missing', status: 409 })
  })
})

describe('evidence row download button', () => {
  it('wires each evidence row in the officer ledger to downloadEvidence', () => {
    const table = read('components/organs/AuditTrailTable.jsx')
    expect(table).toContain('downloadEvidence(caseId, e.id)')
    expect(table).toContain('>Download</button>')
  })
})
