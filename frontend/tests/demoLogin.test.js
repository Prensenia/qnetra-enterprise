import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
/** @param {string} path @returns {string} */
const read = path => readFileSync(join(root, path), 'utf8')

describe('demo login keeps passwords out of the client bundle', () => {
  it('has no seeded demo password in the login page', () => {
    const page = read('app/login/page.jsx')
    expect(page).not.toContain('Admin@123')
    expect(page).not.toContain('Auditor@123')
    expect(page).not.toContain('Citizen@123')
    expect(page).not.toContain('persistDemoSession')
    expect(page).toContain('demoLogin(')
  })

  it('signs in through the server route, which reads server environment variables', () => {
    expect(existsSync(join(root, 'app/api/demo-login/route.js'))).toBe(true)
    const route = read('app/api/demo-login/route.js')
    expect(route).toContain('process.env[name]')
    expect(route).not.toContain('Admin@123')
    expect(route).not.toContain('Auditor@123')
    expect(route).not.toContain('Citizen@123')
  })

  it('posts only the email to the demo-login route', () => {
    const api = read('lib/api.js')
    expect(api).toContain("fetch('/api/demo-login'")
    expect(api).toContain('JSON.stringify({ email })')
  })
})
