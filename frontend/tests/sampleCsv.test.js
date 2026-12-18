import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

import { SAMPLE_SBI_CSV } from '../lib/samples.js'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

describe('investigation sample CSV', () => {
  it('uses the canonical ingest header and five data rows', () => {
    const lines = SAMPLE_SBI_CSV.trim().split('\n')
    expect(lines[0]).toBe('source_id,target_id,amount,asset,timestamp,utr,bank_name')
    expect(lines).toHaveLength(6)
  })

  it('is what the investigation page uploads', () => {
    expect(read('app/officer/investigate/[caseId]/page.jsx')).toContain("from '../../../../lib/samples'")
  })
})
