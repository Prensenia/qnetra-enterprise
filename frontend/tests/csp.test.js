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
    // The Sec 63 dossier preview iframe loads a blob: PDF.
    expect(config).toContain("frame-src 'self' blob:")
    expect(config).toContain("object-src 'none'")
    // Next's dev hot-reload runtime needs eval; production stays without it.
    expect(config).toContain("isDev ? \" 'unsafe-eval'\" : ''")
  })

  // N-03: connect-src is limited to self plus the API origin, not every host.
  it('narrows connect-src to the API origin', () => {
    const config = read('next.config.js')
    expect(config).toContain('connect-src ${connectSources.join')
    expect(config).not.toContain("connect-src 'self' https: http: ws: wss:")
    expect(config).toContain('new URL(configured).origin')
    expect(config).toContain('NEXT_PUBLIC_API_URL')
  })
})
