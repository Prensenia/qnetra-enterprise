import { render } from '@testing-library/react'

/** Sign the tab in with a role and token, like the login page does. */
/** @param {string} role @param {string} email */
export function signInAs(role = 'Lead Investigator', email = 'officer@test.in') {
  sessionStorage.setItem('qnetra_token', 'test-token')
  sessionStorage.setItem('qnetra_role', role)
  sessionStorage.setItem('qnetra_user_email', email)
  sessionStorage.setItem('qnetra_user', JSON.stringify({ email, role, name: 'Test User' }))
}

/** Clear both browser stores so each test starts with no draft or session. */
export function clearBrowserStorage() {
  sessionStorage.clear()
  localStorage.clear()
}

/** Render one page component with React Testing Library. */
/** @param {import('react').ReactElement} ui */
export function renderPage(ui) {
  return render(ui)
}
