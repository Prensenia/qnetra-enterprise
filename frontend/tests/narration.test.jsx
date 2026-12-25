import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { getNarration } from '../lib/narration'
import MyCases from '../app/citizen/my-cases/page'
import { api } from './mocks/api.js'
import { clearBrowserStorage, renderPage } from './pages/helpers.js'

vi.mock('../lib/api', async () => await import('./mocks/api.js'))

// The narration is shown on every officer and citizen workspace screen.
describe('screen narration', () => {
  // Every workspace screen has at least one beat to read.
  it('has beats for every workspace screen', () => {
    for (const screen of ['dashboard', 'investigate', 'helpdesk', 'tools', 'vasp', 'dispatch', 'receipt', 'my-cases', 'settings']) {
      expect(getNarration(screen, 'en').length).toBeGreaterThan(0)
    }
  })

  // The investigation guide describes the loaded trail, not one seeded case.
  it('does not read seeded case figures on any investigation', () => {
    const text = getNarration('investigate', 'en').map(beat => beat.text).join(' ')
    expect(text).not.toMatch(/four lakh seventy thousand|WazirX|five hundred|five thousand two hundred/i)
    expect(text).toMatch(/case document/i)
  })
})

describe('my-cases dispute email fallback', () => {
  // A blocked clipboard still gives the user the email as a downloaded file.
  it('downloads the dispute email when the clipboard is blocked', async () => {
    clearBrowserStorage()
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: vi.fn().mockRejectedValue(new Error('denied')) }, configurable: true })
    const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:dispute')
    const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    api.mockResolvedValue([{ case_id: 'CYB-91', scam_type: 'UPI / QR Fraud', amount_inr: 9000, complainant: { name: 'Meera' } }])
    renderPage(<MyCases />)
    await waitFor(() => expect(screen.getByText('CYB-91')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Copy Same-Day Bank Dispute Email' }))
    await waitFor(() => expect(createUrl).toHaveBeenCalled())
    const blob = /** @type {Blob} */ (createUrl.mock.calls[0][0])
    const text = await new Promise(resolve => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.readAsText(blob)
    })
    expect(text).toContain('CYB-91')
    expect(text).toContain('9000')
    expect(click).toHaveBeenCalled()
    createUrl.mockRestore()
    revokeUrl.mockRestore()
    click.mockRestore()
  })
})
