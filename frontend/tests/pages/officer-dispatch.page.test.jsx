import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import DispatchPage from '../../app/officer/cases/[caseId]/dispatch/page'
import { api, fetchCaseAuditTrail } from '../mocks/api.js'
import { routeState } from '../mocks/navigation.js'
import { clearBrowserStorage, renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The dispatch page reads the case graph and shows loading, error, empty and resolved addressees.
describe('officer dispatch page', () => {
  // While the graph request is open the case graph card shows loading.
  it('renders the loading state', () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    api.mockReturnValue(new Promise(() => {}))
    fetchCaseAuditTrail.mockReturnValue(new Promise(() => {}))
    renderPage(<DispatchPage />)
    expect(screen.getByRole('heading', { name: 'Zero-Touch Action & Legal Dispatch Center' })).toBeTruthy()
    expect(screen.getByText('Loading…')).toBeTruthy()
  })

  // A failed graph read shows the load error text.
  it('shows the error banner when the graph fails', async () => {
    routeState.params = { caseId: 'CYB-1' }
    api.mockRejectedValue(new Error('boom'))
    fetchCaseAuditTrail.mockResolvedValue({ evidence: [] })
    renderPage(<DispatchPage />)
    await waitFor(() => expect(screen.getByText(/Could not load the case graph — boom/)).toBeTruthy())
  })

  // A graph with no bank or exchange node shows the empty addressee message.
  it('shows the empty addressee state', async () => {
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [], edges: [] })
    fetchCaseAuditTrail.mockResolvedValue({ evidence: [] })
    renderPage(<DispatchPage />)
    await waitFor(() => expect(screen.getByText(/No addressee could be resolved from this case graph/)).toBeTruthy())
  })

  // A bank node is resolved through the bundled helpline list.
  it('resolves a bank node into an addressee', async () => {
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [{ type: 'bank', label: 'HDFC Bank', metadata: { bank: 'HDFC Bank' } }], edges: [] })
    fetchCaseAuditTrail.mockResolvedValue({ evidence: [] })
    renderPage(<DispatchPage />)
    await waitFor(() => expect(screen.getAllByText(/HDFC Bank/).length).toBeGreaterThan(0))
    expect(screen.getByText(/1 nodes/)).toBeTruthy()
  })
})
