import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

import { SAMPLE_HOP_AMOUNT } from '../lib/samples.js'
import { restorationPacketFilename } from '../lib/restoration.js'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

describe('dashboard sample hop amount', () => {
  it('keeps the label, payload and toast on the same amount', () => {
    const page = read('app/officer/dashboard/page.jsx')
    expect(SAMPLE_HOP_AMOUNT).toBe(10000)
    expect(SAMPLE_HOP_AMOUNT.toLocaleString('en-IN')).toBe('10,000')
    expect(page).not.toContain('50,000')
    expect(page).toContain('SAMPLE_HOP_AMOUNT')
  })
})

describe('restoration packet filename', () => {
  it('names Section 107, matching the button label', () => {
    expect(restorationPacketFilename('CYB-2026-103')).toBe('CYB-2026-103_sec107_restoration.txt')
    const page = read('app/officer/cases/[caseId]/dispatch/page.jsx')
    expect(page).toContain('Sec 107')
    expect(page).not.toContain('sec106')
    expect(page).toContain('restorationPacketFilename(caseId)')
  })
})
