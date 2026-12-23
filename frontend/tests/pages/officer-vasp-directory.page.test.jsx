import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import VaspDirectoryPage from '../../app/officer/vasp-directory/page'
import { api } from '../mocks/api.js'
import { renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The directory shows server entries, an empty message, and an error with Retry.
describe('officer vasp-directory page', () => {
  // The initial state is loading.
  it('renders the loading state', () => {
    api.mockReturnValue(new Promise(() => {}))
    renderPage(<VaspDirectoryPage />)
    expect(screen.getByRole('heading', { name: 'VASP & Exchange Intelligence Directory' })).toBeTruthy()
    expect(screen.getByText('Loading the directory…')).toBeTruthy()
  })

  // A server row shows its name.
  it('renders an exchange from the server', async () => {
    api.mockResolvedValue({
      vasps: [{ name: 'CoinDCX', risk_tier: 'MEDIUM', fiu_registered: true, re_id: 'RE-1' }],
      banks: [],
    })
    renderPage(<VaspDirectoryPage />)
    await waitFor(() => expect(screen.getByText('CoinDCX')).toBeTruthy())
    expect(screen.getByText(/FIU-IND Registered/)).toBeTruthy()
  })

  // An empty server list shows the empty message.
  it('renders the empty state when no exchanges are returned', async () => {
    api.mockResolvedValue({ vasps: [], banks: [] })
    renderPage(<VaspDirectoryPage />)
    await waitFor(() => expect(screen.getByText('The directory returned no exchanges.')).toBeTruthy())
  })

  // An unreachable server shows a real error and a Retry, not a bundled copy.
  it('shows an error with Retry when the server is unreachable', async () => {
    api.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    renderPage(<VaspDirectoryPage />)
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('The server did not answer, so no directory is shown.'))
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
    api.mockResolvedValueOnce({ vasps: [{ name: 'CoinDCX', risk_tier: 'LOW', fiu_registered: true, re_id: 'RE-1' }], banks: [] })
    screen.getByRole('button', { name: 'Retry' }).click()
    await waitFor(() => expect(screen.getByText('CoinDCX')).toBeTruthy())
  })
})
