import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import AuditTrailTable from '../../components/organs/AuditTrailTable'
import { fetchCaseAuditTrail } from '../mocks/api.js'
import { renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// Custody errors must never be presented as confirmed empty evidence or history.
describe('audit trail table states', () => {
  it('does not claim empty records before the first request completes', () => {
    fetchCaseAuditTrail.mockReturnValue(new Promise(() => {}))
    renderPage(<AuditTrailTable caseId="CYB-1" />)

    expect(screen.getByText('Reading the server chain…')).toBeTruthy()
    expect(screen.queryByText(/No audit entries are recorded/)).toBeNull()
    expect(screen.queryByText(/No evidence files are stored/)).toBeNull()
  })

  it('shows the read error and retry without empty-record claims', async () => {
    fetchCaseAuditTrail.mockRejectedValue(new Error('Chain unavailable'))
    renderPage(<AuditTrailTable caseId="CYB-1" />)

    expect(await screen.findByText('The audit trail could not be loaded')).toBeTruthy()
    expect(screen.getByText('Chain unavailable')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Retry' }).length).toBe(1)
    expect(screen.queryByText(/No audit entries are recorded/)).toBeNull()
    expect(screen.queryByText(/No evidence files are stored/)).toBeNull()
  })

  it('shows actionable empty states only after a successful empty response', async () => {
    fetchCaseAuditTrail.mockResolvedValue({ entries: [], evidence: [], chain: null })
    renderPage(<AuditTrailTable caseId="CYB-1" />)

    expect(await screen.findByText(/No audit entries are recorded/)).toBeTruthy()
    expect(screen.getByText(/No evidence files are stored/)).toBeTruthy()
    expect(screen.queryByText('The audit trail could not be loaded')).toBeNull()
  })

  it('asks for a case instead of claiming empty records when no case is selected', () => {
    renderPage(<AuditTrailTable caseId="" />)

    expect(screen.getByText('No case selected')).toBeTruthy()
    expect(screen.getByText('Select a case to read its audit trail.')).toBeTruthy()
    expect(screen.getByText('Select a case to see its stored evidence files.')).toBeTruthy()
    expect(screen.queryByText(/No audit entries are recorded/)).toBeNull()
    expect(screen.queryByText(/No evidence files are stored/)).toBeNull()
  })
})
