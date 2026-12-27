import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import OfficerDashboard from '../../app/officer/dashboard/page'
import { api, fetchCaseAuditTrail } from '../mocks/api.js'
import { clearBrowserStorage, renderPage, signInAs } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The dashboard reads the summary and renders the queue, empty, error and auditor states.
describe('officer dashboard page', () => {
  // The summary request shows the loading text until it answers.
  it('renders the loading state', () => {
    clearBrowserStorage()
    api.mockReturnValue(new Promise(() => {}))
    renderPage(<OfficerDashboard />)
    expect(screen.getByText('Loading case queue…')).toBeTruthy()
  })

  // A queue row shows the heading, queue section and case id.
  it('renders the queue with a case', async () => {
    clearBrowserStorage()
    signInAs('Demo Officer')
    sessionStorage.setItem('qnetra_demo_mode', '1')
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: null })
    api.mockImplementation(async path => {
      if (String(path).includes('summary')) {
        return {
          bridge_queue: [{ case_id: 'CYB-1', title: 'Test case', risk_tier: 'HIGH', totals: { INR: { amount: 100000, decimals: 2 } } }],
          traced_totals: { INR: { amount: 100000, decimals: 2 } },
        }
      }
      return []
    })
    renderPage(<OfficerDashboard />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Officer Command Dashboard' })).toBeTruthy())
    expect(screen.getByText('Unified Case Queue')).toBeTruthy()
    expect(screen.getAllByText('CYB-1').length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: /Add sample hop/ })).toBeNull()
  })

  // An empty queue shows both the table empty state and the risk-tier message.
  it('renders the empty queue state', async () => {
    clearBrowserStorage()
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: null })
    api.mockImplementation(async path => (String(path).includes('summary') ? { bridge_queue: [] } : []))
    renderPage(<OfficerDashboard />)
    await waitFor(() => expect(screen.getByText('No cases match this filter')).toBeTruthy())
    expect(screen.getByText('No open cases.')).toBeTruthy()
  })

  // An unreachable backend shows the error and the retry button.
  it('shows the error state when the summary fails', async () => {
    api.mockRejectedValue(new TypeError('Failed to fetch'))
    renderPage(<OfficerDashboard />)
    await waitFor(() => expect(screen.getByText('The server did not answer, so no case queue is shown.')).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
  })

  // KPI cards use the server totals, not just the first page of the queue.
  it('shows server totals when the queue is only one page', async () => {
    clearBrowserStorage()
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: null })
    api.mockImplementation(async path => {
      if (String(path).includes('summary')) {
        return {
          bridge_queue: [{ case_id: 'CYB-1', title: 'Page one', risk_tier: 'HIGH', totals: { INR: { amount: 100000, decimals: 2 } } }],
          bridge_queue_total: 60,
          traced_totals: { INR: { amount: 900000, decimals: 2 }, USDT: { amount: 1234, decimals: 6 } },
          flagged_mule_clusters: 7,
          active_investigations: 60,
        }
      }
      return []
    })
    renderPage(<OfficerDashboard />)
    await waitFor(() => expect(screen.getByText('₹0.09 Cr')).toBeTruthy())
    expect(screen.getByText('$1,234')).toBeTruthy()
    expect(screen.getByText('60')).toBeTruthy()
    expect(screen.getByText('7')).toBeTruthy()
  })

  // An auditor sees the read-only banner.
  it('shows the read-only banner for an auditor', async () => {
    signInAs('Auditor')
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: null })
    api.mockImplementation(async path => (String(path).includes('summary') ? { bridge_queue: [] } : []))
    renderPage(<OfficerDashboard />)
    await waitFor(() => expect(screen.getByText(/Read-Only Compliance Auditor Mode/)).toBeTruthy())
  })
})
