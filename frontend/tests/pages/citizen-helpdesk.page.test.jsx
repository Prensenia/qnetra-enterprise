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
    expect(screen.getByRole('heading', { name: 'Citizen Cyber Fraud Helpdesk' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: '1. Incident Details' })).toBeTruthy()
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
    expect((await screen.findAllByText(/statement\.csv/)).length).toBeGreaterThan(0)
    fireEvent.click(await screen.findByRole('button', { name: 'Submit Complaint' }))
    await waitFor(() => expect(uploadForm).toHaveBeenCalled())
    await waitFor(() => {
      const saved = JSON.parse(sessionStorage.getItem('qnetra_receipt_CYB-TEST') || 'null')
      expect(saved?.sha256).toBe(serverSha)
      expect(saved?.id).toBe('ev-123')
    })
  })

  // A signed-in citizen uploads several files; the single-use token is not sent
  // alongside the bearer session, so the second file is not refused with 403.
  it('uploads every attached file without spending the single-use token', async () => {
    signInAs('Citizen', 'victim@test.in')
    createCitizenCase.mockResolvedValue({ case_id: 'CYB-MULTI', demo: false, upload_token: 'up-token', receipt_token: 'rec-token' })
    uploadForm.mockResolvedValue({ id: 'ev-1', status: 'ok', server_sha256: 'b'.repeat(64), filename: 'statement.csv', size_bytes: 5 })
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
    const files = [
      new File(['one'], 'statement1.csv', { type: 'text/csv' }),
      new File(['two'], 'statement2.csv', { type: 'text/csv' }),
    ]
    fireEvent.change(input, { target: { files } })
    await waitFor(() => expect(screen.getAllByText(/statement2\.csv/).length).toBeGreaterThan(0))
    fireEvent.click(await screen.findByRole('button', { name: 'Submit Complaint' }))
    await waitFor(() => expect(uploadForm).toHaveBeenCalledTimes(2))
    for (const call of uploadForm.mock.calls) {
      const fd = /** @type {FormData} */ (call[1])
      expect(fd.has('upload_token')).toBe(false)
    }
    expect(createCitizenCase).toHaveBeenCalledWith(expect.objectContaining({ evidence_hashes: ['b'.repeat(64), 'b'.repeat(64)] }))
  })

  // A restored draft on the review step with a missing field must not leave the
  // submit button stuck on "Filing…" after validation refuses it.
  it('re-enables submit when validation fails on a restored review draft', async () => {
    signInAs('Citizen', 'victim@test.in')
    sessionStorage.setItem(
      'qnetra_citizen_draft_victim@test.in',
      JSON.stringify({ step: 3, form: { narrative: 'Lost money', complainant_name: 'Test Citizen', mobile: '', city: 'Chandigarh', victim_bank: 'HDFC Bank', amount_inr: '5000', utrs: ['432918475612'] }, messages: [], files: [], lang: 'en', ncrpId: '' }),
    )
    renderPage(<CitizenHelpdesk />)
    const submit = await screen.findByRole('button', { name: 'Submit Complaint' })
    fireEvent.click(submit)
    await waitFor(() => expect(screen.getByText('Enter a 10-digit mobile number.')).toBeTruthy())
    const after = screen.getByRole('button', { name: 'Submit Complaint' })
    expect(/** @type {HTMLButtonElement} */ (after).disabled).toBe(false)
    expect(createCitizenCase).not.toHaveBeenCalled()
  })

  // The chat paperclip adds files to the same complaint the form submits.
  it('submits a file attached from the Q-Sahayak chat paperclip', async () => {
    signInAs('Citizen', 'victim@test.in')
    createCitizenCase.mockResolvedValue({ case_id: 'CYB-CHAT', demo: false, upload_token: 'up-token', receipt_token: 'rec-token' })
    uploadForm.mockResolvedValue({ id: 'ev-chat', status: 'ok', server_sha256: 'b'.repeat(64), filename: 'chat.csv', size_bytes: 3 })
    const { container } = renderPage(<CitizenHelpdesk />)
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test Citizen' } })
    fireEvent.change(screen.getByLabelText('Mobile number'), { target: { value: '9876543210' } })
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Chandigarh' } })
    fireEvent.change(screen.getByLabelText('Brief Narrative'), { target: { value: 'Lost money on a fake UPI link.' } })
    const botInput = /** @type {HTMLInputElement} */ (container.querySelector('input[aria-label="Attach file to Q-Sahayak"]'))
    fireEvent.change(botInput, { target: { files: [new File(['abc'], 'chat.csv', { type: 'text/csv' })] } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    fireEvent.change(screen.getByLabelText('Victim Bank'), { target: { value: 'HDFC Bank' } })
    fireEvent.change(screen.getByLabelText('Amount Lost (INR)'), { target: { value: '5000' } })
    fireEvent.change(screen.getByLabelText('12-Digit UTR / RRN Number'), { target: { value: '432918475612' } })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await screen.findByRole('button', { name: 'Submit Complaint' })
    fireEvent.click(screen.getByRole('button', { name: 'Submit Complaint' }))
    await waitFor(() => expect(createCitizenCase).toHaveBeenCalled())
    expect(createCitizenCase).toHaveBeenCalledWith(expect.objectContaining({ evidence_hashes: ['b'.repeat(64)] }))
  })

  // The amount and attachments are marked as claimed by victim, and the banner
  // states that 1930/CFCFRMS already routes the first-hop hold.
  it('marks the amount as claimed by victim and credits 1930 routing', async () => {
    sessionStorage.setItem(
      'qnetra_citizen_draft_',
      JSON.stringify({ step: 2, form: { narrative: 'Lost money', victim_bank: 'HDFC Bank', amount_inr: '5000', utrs: ['432918475612'] }, messages: [], files: [], lang: 'en', ncrpId: '' }),
    )
    renderPage(<CitizenHelpdesk />)
    expect(screen.getByText(/already routes a first-hop hold to bank nodal officers/)).toBeTruthy()
    await waitFor(() => expect(screen.getByText(/Claimed by victim\./)).toBeTruthy())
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
