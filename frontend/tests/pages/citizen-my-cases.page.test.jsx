import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import MyCases from '../../app/citizen/my-cases/page'
import { api } from '../mocks/api.js'
import { clearBrowserStorage, renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// My Cases lists the signed-in citizen's complaints and shows each failure mode.
describe('citizen my-cases page', () => {
  // No complaints yet gives the start-a-complaint pointer.
  it('renders the heading and the empty state', async () => {
    clearBrowserStorage()
    api.mockResolvedValue([])
    renderPage(<MyCases />)
    expect(screen.getByRole('heading', { name: 'My Cases' })).toBeTruthy()
    await waitFor(() => expect(screen.getByText('You have not filed a complaint yet.')).toBeTruthy())
  })

  // A returned row shows the case id, scam type and amount.
  it('renders returned cases', async () => {
    clearBrowserStorage()
    api.mockResolvedValue([{ case_id: 'CYB-1', scam_type: 'UPI / QR Fraud', amount_inr: 5000, description: 'Lost money' }])
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('CYB-1')).toBeTruthy())
    expect(screen.getByText(/UPI \/ QR Fraud/)).toBeTruthy()
  })

  // A failed read shows the error banner with a retry control.
  it('shows the error state when the server fails', async () => {
    api.mockRejectedValue(new Error('Network down'))
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('Your cases could not be loaded')).toBeTruthy())
    expect(screen.getByText('Network down')).toBeTruthy()
  })
})
