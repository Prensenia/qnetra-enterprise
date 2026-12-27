import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import InvestigatePage from '../../app/officer/investigate/[caseId]/page'
import { api, fetchCaseAuditTrail, fetchCaseCashoutHops, fetchCasePersons, fetchGraphAnalytics, fetchWalletRisk, uploadForm } from '../mocks/api.js'
import { routeState } from '../mocks/navigation.js'
import { clearBrowserStorage, renderPage, signInAs } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))
vi.mock('../../components/organs/GraphCanvas', async () => {
  const { forwardRef } = await import('react')
  return { default: forwardRef(() => null) }
})
vi.mock('../../hooks/useFileIngest', () => ({
  computeSha256Hex: async () => 'b'.repeat(64),
  useFileIngest: () => ({
    hash: '',
    mapped: [],
    ingest: async () => ({ hash: 'b'.repeat(64), mapped: [], rows: [], headerIndex: 0 }),
  }),
}))

// The investigation page loads a case graph and shows loading, missing, empty, error and ready states.
describe('officer investigate page', () => {
  // While the graph request is open the case loading text is shown.
  it('renders the loading state', () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    api.mockReturnValue(new Promise(() => {}))
    renderPage(<InvestigatePage />)
    expect(screen.getByText('Loading case CYB-1…')).toBeTruthy()
  })

  // A 404 shows the not-found state.
  it('shows the not-found state on a 404', async () => {
    routeState.params = { caseId: 'CYB-1' }
    api.mockRejectedValue({ status: 404 })
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Case CYB-1 not found' })).toBeTruthy())
  })

  // A case with no nodes shows the empty state.
  it('shows the empty graph state', async () => {
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [], edges: [] })
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Case CYB-1 has no graph' })).toBeTruthy())
  })

  // A failed graph request shows the error heading and banner.
  it('shows the error state when the graph fails', async () => {
    routeState.params = { caseId: 'CYB-1' }
    api.mockRejectedValue(new Error('boom'))
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Case CYB-1 could not be loaded' })).toBeTruthy())
    expect(screen.getByText('The server did not return this case')).toBeTruthy()
  })

  // A graph with a node shows the workbench heading and dossier button.
  it('renders the workbench with nodes', async () => {
    clearBrowserStorage()
    signInAs('Demo Officer')
    sessionStorage.setItem('qnetra_demo_mode', '1')
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [{ id: 'n1', label: 'Wallet One', type: 'wallet' }], edges: [] })
    fetchGraphAnalytics.mockResolvedValue({ node_count: 1, choke_point: { node: 'n1' }, patterns: [] })
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: { verified: true } })
    fetchWalletRisk.mockResolvedValue(null)
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Investigation: CYB-1' })).toBeTruthy())
    expect(screen.getByRole('button', { name: 'Sec 63(4) BSA Dossier — Issue from server' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Load Sample SBI Fraud CSV (Demo)' })).toBeNull()
    expect(fetchGraphAnalytics).toHaveBeenCalledWith('CYB-1')
  })

  // A failed analytics read says it is unavailable instead of loading forever.
  it('shows an unavailable message when graph analytics fails', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [{ id: 'n1', label: 'Wallet One', type: 'wallet' }], edges: [] })
    fetchGraphAnalytics.mockRejectedValue(new Error('analytics down'))
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: { verified: true } })
    fetchWalletRisk.mockResolvedValue(null)
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Investigation: CYB-1' })).toBeTruthy())
    await waitFor(() => expect(screen.getByText('Graph intelligence is not available for this case.')).toBeTruthy())
  })

  // Opening a second case clears the first case's intelligence and loads the new one.
  it('clears the old analytics when the case id changes', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [{ id: 'n1', label: 'Wallet One', type: 'wallet' }], edges: [] })
    fetchGraphAnalytics.mockResolvedValueOnce({ node_count: 1, choke_point: { node: 'n1' }, patterns: [{ rule: 'mixer', title: 'Old case pattern', description: 'from first case' }] })
    fetchGraphAnalytics.mockRejectedValueOnce(new Error('analytics down'))
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: { verified: true } })
    fetchWalletRisk.mockResolvedValue(null)
    const { rerender: swap } = renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByText(/Old case pattern/)).toBeTruthy())
    routeState.params = { caseId: 'CYB-2' }
    swap(<InvestigatePage />)
    await waitFor(() => expect(screen.getByText('Graph intelligence is not available for this case.')).toBeTruthy())
    expect(screen.queryByText(/Old case pattern/)).toBeNull()
    expect(fetchGraphAnalytics).toHaveBeenCalledWith('CYB-2')
  })

  // A server response without sha256 is shown as missing, never as the browser digest.
  it('does not present the browser digest as the server digest', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [{ id: 'n1', label: 'Wallet One', type: 'wallet' }], edges: [] })
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [{ id: 'ev-1', filename: 's.csv', sha256: 'a'.repeat(64) }], chain: { verified: true } })
    fetchWalletRisk.mockResolvedValue(null)
    uploadForm.mockResolvedValue({ rows: 1 })
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Investigation: CYB-1' })).toBeTruthy())
    const input = /** @type {HTMLInputElement} */ (document.getElementById('evidence-csv-input'))
    const file = new File(['utr,amount\n1,2'], 's.csv', { type: 'text/csv' })
    fireEvent.change(input, { target: { files: [file] } })
    await waitFor(() => expect(screen.getByText('not returned by the server')).toBeTruthy())
    expect(screen.queryByText('b'.repeat(64))).toBeNull()
    expect(screen.getByText('Stored bytes could not be matched to the chain row')).toBeTruthy()
  })

  // On a 390 px screen the canvas comes first and the chart and long lists fold to summary rows.
  it('puts the canvas first on a narrow screen and folds the ledger and timeline', async () => {
    clearBrowserStorage()
    signInAs('Demo Officer')
    const originalMatchMedia = window.matchMedia
    window.matchMedia = /** @type {typeof window.matchMedia} */ (() => /** @type {MediaQueryList} */ ({
      matches: true,
      media: '(max-width: 639px)',
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }))
    try {
      routeState.params = { caseId: 'CYB-1' }
      api.mockResolvedValue({ nodes: [{ id: 'n1', label: 'Wallet One', type: 'wallet', timestamp: '2026-12-12T10:00:00Z' }], edges: [] })
      fetchGraphAnalytics.mockResolvedValue({ node_count: 1, choke_point: { node: 'n1' }, patterns: [] })
      fetchCaseAuditTrail.mockResolvedValue({
        entries: [{ action: 'READ_CASE_GRAPH', actor_id: 'officer@test.in', prev_hash: 'a', expected_prev_hash: 'a', payload_sha256: 'a', timestamp_utc: '2026-12-12T10:00:00Z' }],
        evidence: [],
        chain: { verified: true },
      })
      fetchWalletRisk.mockResolvedValue(null)
      renderPage(<InvestigatePage />)
      await waitFor(() => expect(screen.getByRole('heading', { name: 'Investigation: CYB-1' })).toBeTruthy())
      // The canvas main gets order-1 on a phone, before the two asides.
      expect(/** @type {HTMLElement} */ (document.querySelector('main')).className).toContain('order-1')
      const ledgerButton = await /** @type {Promise<HTMLElement>} */ (waitFor(() => screen.getByRole('button', { name: /Audit ledger, 1 entry/ })))
      expect(ledgerButton.getAttribute('aria-expanded')).toBe('false')
      expect(screen.queryByText('Chain-of-Custody Audit Ledger')).toBeNull()
      const timelineButton = screen.getByRole('button', { name: /Timeline, 1 event/ })
      expect(timelineButton.getAttribute('aria-expanded')).toBe('false')
      // First tap opens the ledger with its entries; second tap closes it again.
      fireEvent.click(ledgerButton)
      expect(ledgerButton.getAttribute('aria-expanded')).toBe('true')
      expect(screen.getByText('Chain-of-Custody Audit Ledger')).toBeTruthy()
      expect(screen.getByText('READ_CASE_GRAPH')).toBeTruthy()
      fireEvent.click(ledgerButton)
      expect(ledgerButton.getAttribute('aria-expanded')).toBe('false')
      expect(screen.queryByText('Chain-of-Custody Audit Ledger')).toBeNull()
      // The timeline fold opens on tap too.
      fireEvent.click(timelineButton)
      expect(screen.getByText('Merged Artefact Timeline')).toBeTruthy()
    } finally {
      window.matchMedia = originalMatchMedia
    }
  })

  // The Money trail tab reads persons and hops and keeps the graph tab as the default view.
  it('shows the money trail tab with person records and the cash-out trail', async () => {
    clearBrowserStorage()
    routeState.params = { caseId: 'CYB-1' }
    api.mockResolvedValue({ nodes: [{ id: 'n1', label: 'Wallet One', type: 'wallet' }], edges: [], totals: { INR: { amount: 1000, decimals: 2 } } })
    fetchGraphAnalytics.mockResolvedValue({ node_count: 1, choke_point: { node: 'n1' }, patterns: [], scam_patterns: [] })
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: { verified: true } })
    fetchWalletRisk.mockResolvedValue(null)
    fetchCasePersons.mockResolvedValue({ persons: [{ id: 'p1', name: 'Made Up Accused', role: 'suspect', phones: [], upi_ids: [], linked_node_ids: [] }] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    renderPage(<InvestigatePage />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Investigation: CYB-1' })).toBeTruthy())
    fireEvent.click(screen.getByRole('tab', { name: 'Money trail' }))
    await waitFor(() => expect(screen.getByText('Made Up Accused')).toBeTruthy())
    expect(screen.getByText('No cash-out hops')).toBeTruthy()
    expect(fetchCasePersons).toHaveBeenCalledWith('CYB-1')
    expect(fetchCaseCashoutHops).toHaveBeenCalledWith('CYB-1')
  })
})
