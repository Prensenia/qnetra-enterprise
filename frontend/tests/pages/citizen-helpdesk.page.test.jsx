import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import CitizenHelpdesk from '../../app/citizen/helpdesk/page'
import { createCitizenCase, uploadForm } from '../mocks/api.js'
import { clearBrowserStorage, renderPage, signInAs } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))
vi.mock('../../hooks/useFileIngest', () => ({ computeSha256Hex: vi.fn(async () => 'b'.repeat(64)) }))

// The citizen helpdesk renders its three steps, validates input and reports submit failures.
describe('citizen helpdesk page', () => {
  beforeEach(() => {
    clearBrowserStorage()
  })

  // Step 1 shows the heading, personal fields, language group and Next control.
  it('renders the heading and step 1 controls', () => {
    signInAs('Citizen', 'victim@test.in')
    renderPage(<CitizenHelpdesk />)
    expect(screen.getByRole('heading', { name: 'Citizen Cyber Fraud Helpdesk — 1. Incident Details' })).toBeTruthy()
    expect(screen.getByLabelText('Full name')).toBeTruthy()
    expect(screen.getByLabelText('Mobile number')).toBeTruthy()
    expect(screen.getByLabelText('City')).toBeTruthy()
    expect(screen.getByRole('group', { name: 'Language' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Next' })).toBeTruthy()
  })

  // A blank narrative marks the field instead of moving to step 2.
  it('shows the narrative validation error on Next', () => {
    renderPage(<CitizenHelpdesk />)
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText('Describe what happened.')).toBeTruthy()
  })

  // The stored receipt keeps the server digest and evidence id from the upload response.
  it('stores the server digest and evidence id from the upload receipt', async () => {
    signInAs('Citizen', 'victim@test.in')
    const serverSha = 'a'.repeat(64)
    createCitizenCase.mockResolvedValue({ case_id: 'CYB-TEST', demo: false, upload_token: 'up-token', receipt_token: 'rec-token' })
    uploadForm.mockResolvedValue({ id: 'ev-123', status: 'ok', server_sha256: serverSha, filename: 'statement.csv', size_bytes: 5 })
    const { container } = renderPage(<CitizenHelpdesk />)
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test Citizen' } })
    fireEvent.change(screen.getByLabelText('Mobile number'), { target: { value: '9876543210' } })
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Chandigarh' } })
    fireEvent.change(screen.getByLabelText('Brief Narrative'), { target: { value: 'Lost money on a fake UPI link.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    fireEvent.change(screen.getByLabelText('Victim Bank'), { target: { value: 'HDFC Bank' } })
    fireEvent.change(screen.getByLabelText('Amount Lost (INR)'), { target: { value: '5000' } })
    fireEvent.change(screen.getByLabelText('12-Digit UTR / RRN Number'), { target: { value: '432918475612' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    const input = /** @type {HTMLInputElement} */ (container.querySelector('input[aria-label="Attach evidence files"]'))
    const file = new File(['hello'], 'statement.csv', { type: 'text/csv' })
    fireEvent.change(input, { target: { files: [file] } })
    await screen.findByText(/statement\.csv/)
    fireEvent.click(await screen.findByRole('button', { name: 'Submit Complaint' }))
    await waitFor(() => expect(uploadForm).toHaveBeenCalled())
    await waitFor(() => {
      const saved = JSON.parse(sessionStorage.getItem('qnetra_receipt_CYB-TEST') || 'null')
      expect(saved?.sha256).toBe(serverSha)
      expect(saved?.id).toBe('ev-123')
    })
  })

  // A failed filing shows the complaint error banner on the review step.
  it('shows the submit error when the server rejects the complaint', async () => {
    signInAs('Citizen', 'victim@test.in')
    createCitizenCase.mockRejectedValue(new Error('Down'))
    renderPage(<CitizenHelpdesk />)
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test Citizen' } })
    fireEvent.change(screen.getByLabelText('Mobile number'), { target: { value: '9876543210' } })
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Chandigarh' } })
    fireEvent.change(screen.getByLabelText('Brief Narrative'), { target: { value: 'Lost money on a fake UPI link.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    fireEvent.change(screen.getByLabelText('Victim Bank'), { target: { value: 'HDFC Bank' } })
    fireEvent.change(screen.getByLabelText('Amount Lost (INR)'), { target: { value: '5000' } })
    fireEvent.change(screen.getByLabelText('12-Digit UTR / RRN Number'), { target: { value: '432918475612' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Submit Complaint' }))
    await waitFor(() => expect(screen.getByText('The complaint was not filed')).toBeTruthy())
    expect(screen.getByText('Down')).toBeTruthy()
  })
})
