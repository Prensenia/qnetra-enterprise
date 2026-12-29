import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import CaseSubmitted from '../../app/citizen/case-submitted/[caseId]/page'
import { fetchCitizenCase } from '../mocks/api.js'
import { routeState } from '../mocks/navigation.js'
import { clearBrowserStorage, renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The receipt page reads the case from the server and shows the receipt or an error.
describe('citizen case-submitted page', () => {
  // While the case is loading the page states it.
  it('renders the loading state', () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    fetchCitizenCase.mockReturnValue(new Promise(() => {}))
    renderPage(<CaseSubmitted />)
    expect(screen.getByText('Loading receipt…')).toBeTruthy()
  })

  // A missing case shows the not-found error and keeps the id visible.
  it('shows the not-found message for a null record', async () => {
    routeState.params = { caseId: 'CYB-1' }
    fetchCitizenCase.mockResolvedValue(null)
    renderPage(<CaseSubmitted />)
    await waitFor(() => expect(screen.getByText(/No case with this id was found\./)).toBeTruthy())
  })

  // A failed request shows its message.
  it('shows the error state when the server fails', async () => {
    routeState.params = { caseId: 'CYB-1' }
    fetchCitizenCase.mockRejectedValue(new Error('Serve unavailable'))
    renderPage(<CaseSubmitted />)
    await waitFor(() => expect(screen.getByText(/Serve unavailable/)).toBeTruthy())
  })

  // A stored record shows the registered heading and acknowledgement id.
  it('renders the receipt with the case id', async () => {
    routeState.params = { caseId: 'CYB-1' }
    fetchCitizenCase.mockResolvedValue({ created_at: '2026-12-01T10:00:00Z', victim_bank: 'HDFC Bank' })
    renderPage(<CaseSubmitted />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Case Registered Successfully' })).toBeTruthy())
    expect(screen.getByText('CYB-1')).toBeTruthy()
    expect(screen.getByText(/claimed by victim/)).toBeTruthy()
    expect(screen.getByText(/did not change after upload, not that its contents are true/)).toBeTruthy()
  })

  // The victim's bank is stored on the complaint's victim node; the receipt
  // still shows that bank's fraud desk when no top-level bank field exists.
  it('shows the bank fraud desk from the victim node', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-3' }
    fetchCitizenCase.mockResolvedValue({
      created_at: '2026-12-01T10:00:00Z',
      nodes: [{ id: 'VICTIM', type: 'BankAccount', metadata: { bank: 'HDFC Bank' } }],
      evidence: [],
    })
    renderPage(<CaseSubmitted />)
    await waitFor(() => expect(screen.getByText(/HDFC Bank/)).toBeTruthy())
    expect(screen.getByText(/1800-1600/)).toBeTruthy()
  })

  // Every uploaded evidence file appears on the receipt, not only the first.
  it('lists every evidence file returned by the server', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-4' }
    fetchCitizenCase.mockResolvedValue({
      created_at: '2026-12-01T10:00:00Z',
      evidence: [
        { id: 'ev-1', sha256: '1'.repeat(64), filename: 'statement1.csv' },
        { id: 'ev-2', sha256: '2'.repeat(64), filename: 'statement2.csv' },
      ],
    })
    renderPage(<CaseSubmitted />)
    await waitFor(() => expect(screen.getByText('ev-1')).toBeTruthy())
    expect(screen.getByText('ev-2')).toBeTruthy()
    expect(screen.getByText('1'.repeat(64))).toBeTruthy()
    expect(screen.getByText('2'.repeat(64))).toBeTruthy()
    expect(screen.getByText(/statement2\.csv/)).toBeTruthy()
  })

  // The server evidence row is shown when the tab has no local receipt copy.
  it('shows the server evidence digest when no local receipt is stored', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-2' }
    fetchCitizenCase.mockResolvedValue({
      created_at: '2026-12-01T10:00:00Z',
      evidence: [{ id: 'ev-42', sha256: 'a'.repeat(64), filename: 'statement.csv' }],
    })
    renderPage(<CaseSubmitted />)
    await waitFor(() => expect(screen.getByText('ev-42')).toBeTruthy())
    expect(screen.getByText('a'.repeat(64))).toBeTruthy()
    expect(screen.queryByText('no file attached')).toBeNull()
  })
})
