// Session helpers.
//
// Role, token and user identity live in sessionStorage, which is per tab. That is
// what lets the citizen keep her receipt in tab 1 while an investigator signs in
// in tab 2 — before this, both tabs shared one localStorage role and the second
// sign-in silently converted the first tab.
//
// localStorage is still read as a fallback, but only when this tab has no key of
// its own, so an already-open tab survives the upgrade. Nothing ever writes to
// localStorage here: a write is a statement about *this* tab, not the browser.

const SESSION_KEYS = ['qnetra_token', 'qnetra_role', 'qnetra_user', 'qnetra_user_email', 'qnetra_demo_mode']

function storage(kind) {
  try {
    return kind === 'session' ? window.sessionStorage : window.localStorage
  } catch {
    return null
  }
}

export function sessionGet(key) {
  if (typeof window === 'undefined') return null
  const session = storage('session')
  if (session) {
    try {
      const own = session.getItem(key)
      if (own !== null) return own
    } catch {}
  }
  const legacy = storage('local')
  if (!legacy) return null
  try {
    return legacy.getItem(key)
  } catch {
    return null
  }
}

export function sessionSet(key, value) {
  if (typeof window === 'undefined') return
  const session = storage('session')
  if (!session) return
  try {
    session.setItem(key, String(value))
    // A legacy copy would let a brand-new tab inherit this role silently.
    storage('local')?.removeItem(key)
  } catch {}
}

export function sessionRemove(key) {
  if (typeof window === 'undefined') return
  const session = storage('session')
  if (!session) return
  try {
    session.removeItem(key)
  } catch {}
}

/** Sign-out: drop this tab's session and any legacy copy the old build wrote. */
export function clearSession() {
  if (typeof window === 'undefined') return
  SESSION_KEYS.forEach(key => {
    sessionRemove(key)
    const legacy = storage('local')
    try { legacy?.removeItem(key) } catch {}
  })
}

/**
 * Called on a successful sign-in: a fresh tab must not inherit a role that a
 * previous build left in localStorage.
 */
export function purgeLegacySession() {
  if (typeof window === 'undefined') return
  const legacy = storage('local')
  SESSION_KEYS.forEach(key => {
    try { legacy?.removeItem(key) } catch {}
  })
}
