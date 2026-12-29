import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import DilutionCalculator from '../../components/organs/DilutionCalculator'
import { calculateDilution } from '../mocks/api.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

describe('dilution calculator method label', () => {
  it('names the proportional method and shows the server method reason on the result', async () => {
    calculateDilution.mockResolvedValue({
      method: 'proportional_dilution_v1',
      method_reason: 'Pre-balance is treated as clean; each receipt splits the tainted amount by the balance it joins.',
      steps: [],
    })
    render(<DilutionCalculator />)
    expect(screen.getByText(/Method: proportional dilution \(proportional_dilution_v1\)/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Calculate' }))
    await waitFor(() => expect(screen.getByText(/Pre-balance is treated as clean/)).toBeTruthy())
  })
})
