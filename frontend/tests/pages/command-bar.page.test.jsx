import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { router } from '../mocks/navigation.js'
import CommandBar from '../../components/CommandBar'
import { api } from '../mocks/api.js'
import { renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

describe('command bar health pills', () => {
  // /health sends database_connected at the top level; the pill must read it.
  it('shows PostgreSQL connected from the flat health field', async () => {
    api.mockResolvedValue({ status: 'ok', database_connected: true, graph: { enabled: false }, rpc_adapter: 'ethplorer(public)+trongrid/tronscan(public)' })
    renderPage(<CommandBar />)
    await waitFor(() => expect(screen.getByTitle('Database connected')).toBeTruthy())
  })

  // Neo4j enabled but unreachable is a warning title, not a green graph query pill.
  it('shows Neo4j as unreachable when health says enabled but down', async () => {
    api.mockResolvedValue({ status: 'ok', database_connected: true, graph: { enabled: true, status: 'unreachable' }, rpc_adapter: 'ethplorer(public)+trongrid/tronscan(public)' })
    renderPage(<CommandBar />)
    await waitFor(() => expect(screen.getByTitle('Neo4j enabled but unreachable — reads fall back to the stored case data')).toBeTruthy())
  })

  // The RPC pill is green only when /health names a real on-chain source.
  it('shows the on-chain sources named by health', async () => {
    api.mockResolvedValue({ status: 'ok', database_connected: true, graph: { enabled: false }, rpc_adapter: 'ethplorer(public)+trongrid/tronscan(public)' })
    renderPage(<CommandBar />)
    await waitFor(() => expect(screen.getByTitle('On-chain sources: ethplorer(public)+trongrid/tronscan(public)')).toBeTruthy())
  })

  // No configured source keeps the RPC pill off, with no fallback claim.
  it('shows the RPC pill off when health reports no source', async () => {
    api.mockResolvedValue({ status: 'ok', database_connected: true, graph: { enabled: false }, rpc_adapter: 'none' })
    renderPage(<CommandBar />)
    await waitFor(() => expect(screen.getByTitle('No on-chain data source configured')).toBeTruthy())
  })

  // A failed health call shows the database as not reachable.
  it('shows PostgreSQL as not reachable when health fails', async () => {
    api.mockRejectedValue(new TypeError('Failed to fetch'))
    renderPage(<CommandBar />)
    await waitFor(() => expect(screen.getByTitle('Database not reachable')).toBeTruthy())
  })

  // The seeded jury case id does not start with CYB- but must still open the case.
  it('opens the case for a CP-CYBER case id instead of running a wallet lookup', async () => {
    api.mockResolvedValue({ status: 'ok', database_connected: true })
    renderPage(<CommandBar />)
    const input = screen.getByLabelText('Search FIR ID, wallet or UPI')
    fireEvent.change(input, { target: { value: 'cp-cyber-2026-001' } })
    const form = input.closest('form')
    if (!form) throw new Error('search form missing')
    fireEvent.submit(form)
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/officer/investigate/CP-CYBER-2026-001'))
  })
})
