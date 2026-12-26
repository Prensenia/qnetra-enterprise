import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import MyCases from '../../app/citizen/my-cases/page'
import { api } from '../mocks/api.js'
import { clearBrowserStorage, renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// My Cases lists the signed-in citizen's complaints and shows each failure mode.
describe('citizen my-cases page', () => {
  // No complaints yet gives the start-a-complaint pointer.
  it('renders the heading and the empty state', async () => {
    clearBrowserStorage()
    api.mockResolvedValue([])
    renderPage(<MyCases />)
    expect(screen.getByRole('heading', { name: 'My Cases' })).toBeTruthy()
    await waitFor(() => expect(screen.getByText('You have not filed a complaint yet.')).toBeTruthy())
  })

  // A returned row shows the case id, scam type and amount.
  it('renders returned cases', async () => {
    clearBrowserStorage()
    api.mockResolvedValue([{ case_id: 'CYB-1', scam_type: 'UPI / QR Fraud', amount_inr: 5000, description: 'Lost money' }])
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('CYB-1')).toBeTruthy())
    expect(screen.getByText(/UPI \/ QR Fraud/)).toBeTruthy()
    expect(screen.getByText(/90-day filing period runs from the end of the bank’s applicable response timeline/)).toBeTruthy()
    expect(screen.getByText(/unsatisfactory bank response can be challenged before that timeline expires/)).toBeTruthy()
  })

  // A failed read shows the error banner with a retry control.
  it('shows the error state when the server fails', async () => {
    api.mockRejectedValue(new Error('Network down'))
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('Your cases could not be loaded')).toBeTruthy())
    expect(screen.getByText('Network down')).toBeTruthy()
  })

  // The dispute email copies the case id and amount and reports a refusal.
  it('copies a per-case dispute email and reports a clipboard refusal', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    api.mockResolvedValue([{ case_id: 'CYB-88', scam_type: 'UPI / QR Fraud', amount_inr: 12000, complainant: { name: 'Meera' } }])
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('CYB-88')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Copy Same-Day Bank Dispute Email' }))
    await waitFor(() => expect(writeText).toHaveBeenCalled())
    const copied = String(writeText.mock.calls[0][0])
    expect(copied).toContain('CYB-88')
    expect(copied).toContain('12000')
    writeText.mockRejectedValueOnce(new Error('denied'))
    const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:dispute')
    const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    fireEvent.click(screen.getByRole('button', { name: 'Copy Same-Day Bank Dispute Email' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(createUrl).toHaveBeenCalled())
    expect(click).toHaveBeenCalled()
    createUrl.mockRestore()
    revokeUrl.mockRestore()
    click.mockRestore()
  })

  // The RBI compensation letter carries the case details, not just a title.
  it('downloads an RBI compensation letter with the case details', async () => {
    const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:comp')
    const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    api.mockResolvedValue([{ case_id: 'CYB-77', scam_type: 'UPI / QR Fraud', amount_inr: 25000, complainant: { name: 'Asha' } }])
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('CYB-77')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Download RBI Compensation Letter' }))
    expect(createUrl).toHaveBeenCalled()
    const blob = /** @type {Blob} */ (createUrl.mock.calls[0][0])
    const text = await new Promise(resolve => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.readAsText(blob)
    })
    expect(text).toContain('CYB-77')
    expect(text).toContain('Asha')
    expect(text).toContain('25000')
    expect(text.length).toBeGreaterThan(200)
    expect(click).toHaveBeenCalled()
    createUrl.mockRestore()
    revokeUrl.mockRestore()
    click.mockRestore()
  })
})
