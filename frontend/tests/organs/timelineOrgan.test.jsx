import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import TimelineOrgan from '../../components/organs/TimelineOrgan'

// The transaction list shows a known transfer status and leaves an unknown or missing one blank.
describe('timeline organ transfer status', () => {
  it('shows success, failed and pending and leaves an unknown status blank', () => {
    render(
      <TimelineOrgan
        nodes={[]}
        edges={[
          { id: 'e1', source: 'ACC_A', target: 'ACC_B', amount: 100, asset: 'INR', timestamp: '2026-12-12T10:00:00+05:30', status: 'success' },
          { id: 'e2', source: 'ACC_B', target: 'ACC_C', amount: 100, asset: 'INR', timestamp: '2026-12-12T10:01:00+05:30', status: 'failed' },
          { id: 'e3', source: 'ACC_C', target: 'ACC_D', amount: 100, asset: 'INR', timestamp: '2026-12-12T10:02:00+05:30', status: 'pending' },
          { id: 'e4', source: 'ACC_D', target: 'ACC_E', amount: 100, asset: 'INR', timestamp: '2026-12-12T10:03:00+05:30', status: 'mystery' },
          { id: 'e5', source: 'ACC_E', target: 'ACC_F', amount: 100, asset: 'INR', timestamp: '2026-12-12T10:04:00+05:30' },
        ]}
      />,
    )
    expect(screen.getByText('success')).toBeTruthy()
    expect(screen.getByText('failed')).toBeTruthy()
    expect(screen.getByText('pending')).toBeTruthy()
    expect(screen.queryByText('mystery')).toBeNull()
  })
})
