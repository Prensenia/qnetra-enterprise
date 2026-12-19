import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

describe('server chain_verified badge', () => {
  it('passes the server verdict through the API helper', () => {
    const api = read('lib/api.js')
    expect(api).toContain('data.chain_verified')
    expect(api).toContain('anchors_verified')
    expect(api).toContain('chain: {')
  })

  it('shows the server verdict instead of a browser link comparison', () => {
    const table = read('components/organs/AuditTrailTable.jsx')
    expect(table).toContain('chain?.verified')
    expect(table).toContain('SERVER CHAIN VERIFIED')
    expect(table).toContain('SERVER REPORTS')
    expect(table).toContain('anchors_verified')
    expect(table).not.toContain('not returned by the API')
    expect(table).not.toContain("entries.findIndex(entry => entry.expected_prev_hash && entry.prev_hash !== entry.expected_prev_hash)")
  })

  it('gives the investigation page the server chain state', () => {
    const page = read('app/officer/investigate/[caseId]/page.jsx')
    expect(page).toContain('setChain(d.chain || null)')
    expect(page).toContain('chain={chain}')
  })
})
