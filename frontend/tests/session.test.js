import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { clearSession, sessionGet, sessionSet } from '../lib/session.js'

// A tiny in-memory Storage stand-in, enough for the session helpers.
function fakeStorage() {
  const store = new Map()
  return {
    getItem: key => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: key => store.delete(key),
    key: index => Array.from(store.keys())[index] ?? null,
    clear: () => store.clear(),
    get length() {
      return store.size
    },
    _store: store,
  }
}

describe('session helpers', () => {
  let session
  let local

  beforeEach(() => {
    session = fakeStorage()
    local = fakeStorage()
    Object.defineProperty(globalThis, 'window', {
      value: { sessionStorage: session, localStorage: local },
      configurable: true,
    })
  })

  afterEach(() => {
    Reflect.deleteProperty(globalThis, 'window')
  })

  it('writes a value to this tab and drops the legacy copy', () => {
    local.setItem('qnetra_role', 'Citizen')
    sessionSet('qnetra_role', 'Lead Investigator')
    expect(sessionGet('qnetra_role')).toBe('Lead Investigator')
    expect(local.getItem('qnetra_role')).toBeNull()
  })

  it('reads a legacy value only when the tab has none of its own', () => {
    local.setItem('qnetra_token', 'legacy-token')
    expect(sessionGet('qnetra_token')).toBe('legacy-token')
    sessionSet('qnetra_token', 'tab-token')
    expect(sessionGet('qnetra_token')).toBe('tab-token')
  })

  it('returns null without a window', () => {
    Reflect.deleteProperty(globalThis, 'window')
    expect(sessionGet('qnetra_token')).toBeNull()
  })

  it('clearSession empties both storages for every session key', () => {
    sessionSet('qnetra_token', 't')
    sessionSet('qnetra_role', 'Officer')
    local.setItem('qnetra_user', '{"name":"Old"}')
    clearSession()
    expect(session.getItem('qnetra_token')).toBeNull()
    expect(session.getItem('qnetra_role')).toBeNull()
    expect(local.getItem('qnetra_user')).toBeNull()
  })
})
