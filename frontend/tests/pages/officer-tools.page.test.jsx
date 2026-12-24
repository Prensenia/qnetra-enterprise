import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import OfficerTools from '../../app/officer/tools/page'
import { api, fetchWalletHops, fetchWalletRisk } from '../mocks/api.js'
import { renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The tools page loads the case list, chooses a case and runs the wallet risk scorer.
describe('officer tools page', () => {
  // The heading, case picker and default chosen case render; selecting fills the id.
  it('renders the heading, case picker and chosen case', async () => {
    api.mockResolvedValue([{ case_id: 'CYB-1', title: 'Test case' }])
    renderPage(<OfficerTools />)
    expect(screen.getByRole('heading', { name: 'Forensic Tools & Batch Ingest' })).toBeTruthy()
    expect(screen.getByText('none')).toBeTruthy()
    const select = screen.getByLabelText('Select a case')
    await waitFor(() => expect(screen.getByRole('option', { name: /CYB-1/ })).toBeTruthy())
    fireEvent.change(select, { target: { value: 'CYB-1' } })
    expect(screen.getByText('CYB-1')).toBeTruthy()
  })

  // The scorer shows its pending label and the error banner on rejection.
  it('shows the scoring state and the risk error', async () => {
    api.mockResolvedValue([])
    /** @type {(err: unknown) => void} */
    let reject = () => {}
    fetchWalletRisk.mockReturnValue(new Promise((_, r) => { reject = r }))
    fetchWalletHops.mockResolvedValue({ edges: [] })
    renderPage(<OfficerTools />)
    fireEvent.change(screen.getByPlaceholderText('Wallet address'), { target: { value: 'WALLET-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Score wallet' }))
    expect(screen.getByRole('button', { name: 'Scoring…' })).toBeTruthy()
    reject(new Error('boom'))
    await waitFor(() => expect(screen.getByText('Risk engine did not answer')).toBeTruthy())
  })

  // A scored wallet shows the case it came from and says when no hops exist.
  it('shows the matched case and an empty-hop message for a scored wallet', async () => {
    api.mockResolvedValue([])
    fetchWalletRisk.mockResolvedValue({
      score: 70,
      risk_level: 'CRITICAL',
      case_id: 'CASE-WALLET-1',
      source: 'case_graph_rules',
      rule_points: [{ rule: 'Mixer exposure', points: 20, description: 'mixer reachable' }],
      totals: { USDT: 100 },
    })
    fetchWalletHops.mockResolvedValue({ case_id: 'CASE-WALLET-1', edges: [], nodes: [] })
    renderPage(<OfficerTools />)
    fireEvent.change(screen.getByLabelText('Wallet address'), { target: { value: 'WALLET-9' } })
    fireEvent.click(screen.getByRole('button', { name: 'Score wallet' }))
    await waitFor(() => expect(screen.getByText(/Case: CASE-WALLET-1/)).toBeTruthy())
    expect(screen.getByText(/source: case_graph_rules/)).toBeTruthy()
    expect(screen.getByText('No stored hops returned for this wallet.')).toBeTruthy()
  })
})
