import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import ProviderKeysPage from '../../app/officer/settings/api-keys/page'
import { api } from '../mocks/api.js'
import { clearBrowserStorage, renderPage, signInAs } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The BYOK page loads provider state and shows list, empty, error and role states.
describe('officer api-keys page', () => {
  // While the two settings reads are open the loading text is shown.
  it('renders the loading state', () => {
    clearBrowserStorage()
    api.mockReturnValue(new Promise(() => {}))
    renderPage(<ProviderKeysPage />)
    expect(screen.getByRole('heading', { name: 'Model provider keys' })).toBeTruthy()
    expect(screen.getByText('Loading provider state…')).toBeTruthy()
  })

  // A provider row renders its card under the heading.
  it('renders a provider list', async () => {
    clearBrowserStorage()
    signInAs('Lead Investigator')
    api.mockImplementation(async path => {
      if (String(path).includes('chain-keys')) return { providers: [] }
      return { providers: [{ provider: 'gemini', configured: false }], llm_enabled: false }
    })
    renderPage(<ProviderKeysPage />)
    await waitFor(() => expect(screen.getByText('Google Gemini')).toBeTruthy())
    expect(screen.getByText('No key saved for this provider.')).toBeTruthy()
  })

  // No providers returned gives the empty state.
  it('renders the empty state when no providers are returned', async () => {
    clearBrowserStorage()
    api.mockImplementation(async path => (String(path).includes('chain-keys') ? { providers: [] } : { providers: [] }))
    renderPage(<ProviderKeysPage />)
    await waitFor(() => expect(screen.getByText('No provider state')).toBeTruthy())
  })

  // A failed settings read shows the alert text.
  it('shows the error state when loading fails', async () => {
    api.mockRejectedValue(new Error('Settings unavailable'))
    renderPage(<ProviderKeysPage />)
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Settings unavailable'))
    expect(screen.queryByText('OFF at the server')).toBeNull()
  })

  // A non-manager role sees the read-only notice.
  it('shows the role banner for a non-manager', async () => {
    signInAs('Auditor')
    api.mockImplementation(async path => (String(path).includes('chain-keys') ? { providers: [] } : { providers: [] }))
    renderPage(<ProviderKeysPage />)
    await waitFor(() => expect(screen.getByText('Only an administrator or senior officer can read or change provider keys.')).toBeTruthy())
  })
})
