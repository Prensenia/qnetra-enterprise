import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

describe('audit trail auto-load', () => {
  it('reads the chain on open for controlled and uncontrolled tables', () => {
    const table = read('components/organs/AuditTrailTable.jsx')
    expect(table).toContain('if (!caseId || !controlled) return')
    expect(table).toContain('if (onRefreshRef.current) Promise.resolve(onRefreshRef.current())')
  })

  it('lets the investigation page load the chain without waiting for a click', () => {
    const page = read('app/officer/investigate/[caseId]/page.jsx')
    expect(page).toContain('loading={chainLoading} error={chainError} onRefresh={refreshChain}')
  })
})
