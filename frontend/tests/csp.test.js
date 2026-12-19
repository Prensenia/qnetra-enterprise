import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

describe('content security policy', () => {
  it('sets a CSP header that fits the Next app', () => {
    const config = read('next.config.js')
    expect(config).toContain('Content-Security-Policy')
    expect(config).toContain("default-src 'self'")
    expect(config).toContain("script-src 'self' 'unsafe-inline'")
    expect(config).toContain("worker-src 'self' blob:")
    expect(config).toContain("object-src 'none'")
    // Next's dev hot-reload runtime needs eval; production stays without it.
    expect(config).toContain("isDev ? \" 'unsafe-eval'\" : ''")
  })
})
