import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import MoneyTrailPanel from '../../components/organs/MoneyTrailPanel'
import { fetchCaseCashoutHops, fetchCasePersons, resetApiMocks } from '../mocks/api.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// The money trail panel reads persons and hops, and shows totals and pattern matches from the case read.
describe('money trail panel', () => {
  beforeEach(() => resetApiMocks())

  // Both reads are pending, so the panel says it is loading instead of showing empty tables.
  it('shows the loading state', () => {
    fetchCasePersons.mockReturnValue(new Promise(() => {}))
    fetchCaseCashoutHops.mockReturnValue(new Promise(() => {}))
    render(<MoneyTrailPanel caseId="CYB-1" totals={null} analytics={null} />)
    expect(screen.getByText('Loading money trail…')).toBeTruthy()
    expect(fetchCasePersons).toHaveBeenCalledWith('CYB-1')
    expect(fetchCaseCashoutHops).toHaveBeenCalledWith('CYB-1')
  })

  // A full answer shows masked bank fields, the ordered trail with a break marker, patterns and asset totals.
  it('shows persons, trail, patterns and per-asset totals', async () => {
    fetchCasePersons.mockResolvedValue({
      persons: [
        {
          id: 'p1',
          name: 'Made Up Person',
          role: 'mule',
          phones: ['9000000001'],
          upi_ids: ['madeup@upi'],
          bank_account: '123456789012',
          ifsc: 'HDFC0001234',
          fir_reference: 'FIR-11/2026',
          linked_node_ids: ['n1', 'n2'],
        },
      ],
    })
    fetchCaseCashoutHops.mockResolvedValue({
      hops: [
        { id: 'h1', from_party: 'Victim bank', to_party: 'Receiver UPI', amount: 25000, currency: 'INR', occurred_at: '2026-12-12T10:00:00+05:30', source_reference: 'statement row 1', previous_hop_id: null },
        { id: 'h2', from_party: 'Receiver UPI', to_party: 'Exchange desk', amount: 20000, currency: 'INR', occurred_at: '2026-12-12T11:00:00+05:30', source_reference: 'txn id 2', previous_hop_id: 'h1' },
        { id: 'h3', from_party: 'Exchange desk', to_party: 'Wallet', amount: 18000, currency: 'INR', occurred_at: '2026-12-12T12:00:00+05:30', source_reference: 'txn id 3', previous_hop_id: 'h-missing' },
      ],
      chain_linked: false,
      breaks: [{ hop_id: 'h3', reason: 'previous hop h-missing not found' }],
    })
    render(
      <MoneyTrailPanel
        caseId="CYB-1"
        totals={{ INR: { amount: 250000, decimals: 2 }, USDT: { amount: 100, decimals: 6 } }}
        analytics={{
          scam_patterns: [
            {
              id: 'failed_attempts_then_success',
              name: 'Failed attempts then a success',
              weight: 2,
              description: 'Two failed transfers then one success.',
              evidence: [{ kind: 'edge', id: 'f1', field: 'status', value: 'failed' }],
            },
          ],
        }}
      />,
    )
    await waitFor(() => expect(screen.getByText('Made Up Person')).toBeTruthy())
    expect(screen.getByText('mule')).toBeTruthy()
    expect(screen.getByText('9000000001')).toBeTruthy()
    expect(screen.getByText('madeup@upi')).toBeTruthy()
    expect(screen.getByText('••••9012')).toBeTruthy()
    expect(screen.getByText('••••1234')).toBeTruthy()
    expect(screen.getByText('FIR-11/2026')).toBeTruthy()
    expect(screen.queryByText(/123456789012/)).toBeNull()
    expect(screen.queryByText(/HDFC0001234/)).toBeNull()
    expect(screen.getByText('Chain is not linked — break markers shown below')).toBeTruthy()
    expect(screen.getByText('Chain break: previous hop h-missing not found')).toBeTruthy()
    expect(screen.getByText('statement row 1')).toBeTruthy()
    expect(screen.getByText('25,000 INR')).toBeTruthy()
    expect(screen.getByText('Failed attempts then a success')).toBeTruthy()
    expect(screen.getByText('weight 2')).toBeTruthy()
    expect(screen.getByText('edge f1: status = failed')).toBeTruthy()
    expect(screen.getByText('These are investigative leads only. They cannot decide the score alone.')).toBeTruthy()
    expect(screen.getByText('2,50,000')).toBeTruthy()
    expect(screen.getByText('USDT')).toBeTruthy()
  })

  // Empty answers show one plain sentence per block, never a blank panel.
  it('shows plain empty states when the case has no records', async () => {
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('No person records')).toBeTruthy())
    expect(screen.getByText('No cash-out hops')).toBeTruthy()
    expect(screen.getByText('No scam pattern matched this case')).toBeTruthy()
    expect(screen.getByText('No asset totals')).toBeTruthy()
  })

  // A failed read shows an error with Retry, and Retry loads the records again.
  it('shows an error with retry when the reads fail', async () => {
    fetchCasePersons.mockRejectedValueOnce(new Error('boom'))
    fetchCaseCashoutHops.mockRejectedValueOnce(new Error('boom'))
    render(<MoneyTrailPanel caseId="CYB-1" totals={null} analytics={null} />)
    await waitFor(() => expect(screen.getByText('Money trail could not be loaded')).toBeTruthy())
    fetchCasePersons.mockResolvedValue({ persons: [{ id: 'p1', name: 'Made Up Person', role: 'suspect' }] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(screen.getByText('Made Up Person')).toBeTruthy())
  })
})
