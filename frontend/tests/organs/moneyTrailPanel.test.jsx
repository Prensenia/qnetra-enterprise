import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import MoneyTrailPanel from '../../components/organs/MoneyTrailPanel'
import {
  createCaseCashoutHop,
  createCasePerson,
  deleteCaseCashoutHop,
  deleteCasePerson,
  fetchCaseCashoutHops,
  fetchCasePersons,
  resetApiMocks,
  updateCaseCashoutHop,
  updateCasePerson,
} from '../mocks/api.js'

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

  // The add-person form sends the API fields, then reloads the trail and asks for fresh totals.
  it('adds a person from the form and refreshes the trail and totals', async () => {
    const person = {
      id: 'p1',
      name: 'Made Up Person',
      role: 'suspect',
      phones: ['9000000001'],
      upi_ids: ['madeup@upi'],
      bank_account: '123456789012',
      ifsc: 'HDFC0001234',
      fir_reference: 'FIR-11/2026',
      notes: 'note one',
      linked_node_ids: [],
    }
    fetchCasePersons.mockResolvedValueOnce({ persons: [] }).mockResolvedValueOnce({ persons: [person] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    createCasePerson.mockResolvedValue({ id: 'p1' })
    const onCaseChanged = vi.fn()
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} onCaseChanged={onCaseChanged} />)
    await waitFor(() => expect(screen.getByText('No person records')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Add person' }))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'New Suspect' } })
    fireEvent.change(screen.getByLabelText('Role'), { target: { value: 'buyer' } })
    fireEvent.change(screen.getByLabelText('Phone (comma separated)'), { target: { value: '9000000001, 9000000002' } })
    fireEvent.change(screen.getByLabelText('UPI ID (comma separated)'), { target: { value: 'new@upi' } })
    fireEvent.change(screen.getByLabelText('Bank account'), { target: { value: '123456789012' } })
    fireEvent.change(screen.getByLabelText('IFSC'), { target: { value: 'hdfc0001234' } })
    fireEvent.change(screen.getByLabelText('FIR or complaint reference'), { target: { value: 'FIR-12/2026' } })
    fireEvent.change(screen.getByLabelText('Notes'), { target: { value: 'added from tab' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save person' }))
    await waitFor(() =>
      expect(createCasePerson).toHaveBeenCalledWith('CYB-1', {
        name: 'New Suspect',
        role: 'buyer',
        phones: ['9000000001', '9000000002'],
        upi_ids: ['new@upi'],
        bank_account: '123456789012',
        ifsc: 'hdfc0001234',
        fir_reference: 'FIR-12/2026',
        notes: 'added from tab',
      }),
    )
    await waitFor(() => expect(screen.getByText('Made Up Person')).toBeTruthy())
    expect(fetchCasePersons).toHaveBeenCalledTimes(2)
    expect(onCaseChanged).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('form', { name: 'Add person record' })).toBeNull()
  })

  // Empty required fields stop on the client with the same limit the API enforces.
  it('shows a plain message when a person field is empty', async () => {
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('No person records')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Add person' }))
    fireEvent.click(screen.getByRole('button', { name: 'Save person' }))
    expect(screen.getByText('Name is required.')).toBeTruthy()
    expect(createCasePerson).not.toHaveBeenCalled()
  })

  // A refusal from the API is shown in plain words inside the open form.
  it('shows the API error message when a person save fails', async () => {
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    createCasePerson.mockRejectedValue(new Error('Unknown linked_node_ids: NOPE'))
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('No person records')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Add person' }))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'New Suspect' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save person' }))
    await waitFor(() => expect(screen.getByText('Unknown linked_node_ids: NOPE')).toBeTruthy())
    expect(screen.getByText('Person record was not saved')).toBeTruthy()
    expect(screen.getByRole('form', { name: 'Add person record' })).toBeTruthy()
  })

  // Edit opens the form with the stored values and PATCHes the same record.
  it('edits a person record', async () => {
    const person = {
      id: 'p1',
      name: 'Made Up Person',
      role: 'mule',
      phones: ['9000000001'],
      upi_ids: ['madeup@upi'],
      bank_account: '123456789012',
      ifsc: 'HDFC0001234',
      fir_reference: 'FIR-11/2026',
      notes: 'note one',
      linked_node_ids: ['n1'],
    }
    fetchCasePersons.mockResolvedValueOnce({ persons: [person] }).mockResolvedValueOnce({ persons: [{ ...person, name: 'Edited Person' }] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    updateCasePerson.mockResolvedValue({ id: 'p1' })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('Made Up Person')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
    expect(/** @type {HTMLInputElement} */ (screen.getByLabelText('Name')).value).toBe('Made Up Person')
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Edited Person' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save person' }))
    await waitFor(() =>
      expect(updateCasePerson).toHaveBeenCalledWith('CYB-1', 'p1', {
        name: 'Edited Person',
        role: 'mule',
        phones: ['9000000001'],
        upi_ids: ['madeup@upi'],
        bank_account: '123456789012',
        ifsc: 'HDFC0001234',
        fir_reference: 'FIR-11/2026',
        notes: 'note one',
      }),
    )
    await waitFor(() => expect(screen.getByText('Edited Person')).toBeTruthy())
  })

  // Delete needs a second click; Cancel keeps the record and Confirm deletes it.
  it('asks for confirmation before deleting a person record', async () => {
    const person = { id: 'p1', name: 'Made Up Person', role: 'mule', phones: [], upi_ids: [], linked_node_ids: [] }
    fetchCasePersons.mockResolvedValueOnce({ persons: [person] }).mockResolvedValueOnce({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    deleteCasePerson.mockResolvedValue({ deleted: true })
    const onCaseChanged = vi.fn()
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} onCaseChanged={onCaseChanged} />)
    await waitFor(() => expect(screen.getByText('Made Up Person')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(screen.getByText('Delete person record “Made Up Person”? This cannot be undone.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(deleteCasePerson).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))
    await waitFor(() => expect(deleteCasePerson).toHaveBeenCalledWith('CYB-1', 'p1'))
    await waitFor(() => expect(screen.getByText('No person records')).toBeTruthy())
    expect(onCaseChanged).toHaveBeenCalledTimes(1)
  })

  // The add-hop form sends links to persons, nodes and the previous hop, then reloads.
  it('adds a cash-out hop with links and refreshes the trail', async () => {
    const person = { id: 'p1', name: 'Made Up Person', role: 'mule', phones: [], upi_ids: [], linked_node_ids: [] }
    const firstHop = { id: 'h1', from_party: 'Victim bank', to_party: 'Receiver UPI', amount: 25000, currency: 'INR', occurred_at: '2026-12-12T10:00:00+05:30', source_reference: 'row 1', previous_hop_id: null }
    fetchCasePersons.mockResolvedValue({ persons: [person] })
    fetchCaseCashoutHops
      .mockResolvedValueOnce({ hops: [firstHop], chain_linked: true, breaks: [] })
      .mockResolvedValueOnce({ hops: [firstHop, { ...firstHop, id: 'h2', previous_hop_id: 'h1' }], chain_linked: true, breaks: [] })
    createCaseCashoutHop.mockResolvedValue({ id: 'h2' })
    const onCaseChanged = vi.fn()
    render(
      <MoneyTrailPanel
        caseId="CYB-1"
        totals={{}}
        analytics={{ scam_patterns: [] }}
        nodes={[{ id: 'n1', label: 'Wallet One' }]}
        onCaseChanged={onCaseChanged}
      />,
    )
    await waitFor(() => expect(screen.getByText('Made Up Person')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Add hop' }))
    fireEvent.change(screen.getByLabelText('From'), { target: { value: 'Receiver UPI' } })
    fireEvent.change(screen.getByLabelText('To'), { target: { value: 'Exchange desk' } })
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '20000' } })
    fireEvent.change(screen.getByLabelText('Currency'), { target: { value: 'inr' } })
    fireEvent.change(screen.getByLabelText(/Date and time/), { target: { value: '2026-12-12T11:00:00+05:30' } })
    fireEvent.change(screen.getByLabelText('Source reference'), { target: { value: 'txn id 2' } })
    fireEvent.change(screen.getByLabelText('From person (optional)'), { target: { value: 'p1' } })
    fireEvent.change(screen.getByLabelText('To node (optional)'), { target: { value: 'n1' } })
    fireEvent.change(screen.getByLabelText('Previous hop (optional)'), { target: { value: 'h1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save hop' }))
    await waitFor(() =>
      expect(createCaseCashoutHop).toHaveBeenCalledWith('CYB-1', {
        from_party: 'Receiver UPI',
        to_party: 'Exchange desk',
        amount: 20000,
        currency: 'INR',
        occurred_at: '2026-12-12T11:00:00+05:30',
        source_reference: 'txn id 2',
        from_person_id: 'p1',
        to_person_id: null,
        from_node_id: null,
        to_node_id: 'n1',
        previous_hop_id: 'h1',
      }),
    )
    await waitFor(() => expect(fetchCaseCashoutHops).toHaveBeenCalledTimes(2))
    expect(onCaseChanged).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('form', { name: 'Add cash-out hop' })).toBeNull()
  })

  // Escape closes the open person form and focus returns to the button that opened it.
  it('closes the person form on Escape and returns focus to Add person', async () => {
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('No person records')).toBeTruthy())
    const open = screen.getByRole('button', { name: 'Add person' })
    open.focus()
    fireEvent.click(open)
    expect(screen.getByRole('form', { name: 'Add person record' })).toBeTruthy()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('form', { name: 'Add person record' })).toBeNull()
    expect(document.activeElement).toBe(open)
  })

  // Escape on a hop edit form closes it and focus returns to that row's Edit button.
  it('closes the hop form on Escape and returns focus to its Edit button', async () => {
    const hop = { id: 'h1', from_party: 'Victim bank', to_party: 'Receiver UPI', amount: 25000, currency: 'INR', occurred_at: '2026-12-12T10:00:00+05:30', source_reference: 'row 1', previous_hop_id: null }
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [hop], chain_linked: true, breaks: [] })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('row 1')).toBeTruthy())
    const edit = screen.getByRole('button', { name: 'Edit' })
    edit.focus()
    fireEvent.click(edit)
    expect(screen.getByRole('form', { name: 'Edit cash-out hop' })).toBeTruthy()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('form', { name: 'Edit cash-out hop' })).toBeNull()
    expect(document.activeElement).toBe(edit)
  })

  // A non-positive amount is refused before the API call with a plain message.
  it('refuses a hop amount that is not a positive number', async () => {
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops.mockResolvedValue({ hops: [], chain_linked: true, breaks: [] })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('No cash-out hops')).toBeTruthy())
    fireEvent.click(screen.getByRole('button', { name: 'Add hop' }))
    fireEvent.change(screen.getByLabelText('From'), { target: { value: 'Victim bank' } })
    fireEvent.change(screen.getByLabelText('To'), { target: { value: 'Receiver UPI' } })
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '0' } })
    fireEvent.change(screen.getByLabelText('Source reference'), { target: { value: 'row 1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save hop' }))
    expect(screen.getByText('Amount must be a number greater than 0.')).toBeTruthy()
    expect(createCaseCashoutHop).not.toHaveBeenCalled()
  })

  // Edit opens the hop form with stored values; delete asks for confirmation first.
  it('edits and deletes a cash-out hop', async () => {
    const hops = [
      { id: 'h1', from_party: 'Victim bank', to_party: 'Receiver UPI', amount: 25000, currency: 'INR', occurred_at: '2026-12-12T10:00:00+05:30', source_reference: 'row 1', previous_hop_id: null },
      { id: 'h2', from_party: 'Receiver UPI', to_party: 'Exchange desk', amount: 20000, currency: 'INR', occurred_at: '2026-12-12T11:00:00+05:30', source_reference: 'row 2', previous_hop_id: 'h1' },
    ]
    fetchCasePersons.mockResolvedValue({ persons: [] })
    fetchCaseCashoutHops
      .mockResolvedValueOnce({ hops, chain_linked: true, breaks: [] })
      .mockResolvedValueOnce({ hops: [{ ...hops[0], amount: 1500 }], chain_linked: true, breaks: [] })
    updateCaseCashoutHop.mockResolvedValue({ id: 'h1' })
    deleteCaseCashoutHop.mockResolvedValue({ deleted: true })
    render(<MoneyTrailPanel caseId="CYB-1" totals={{}} analytics={{ scam_patterns: [] }} />)
    await waitFor(() => expect(screen.getByText('row 1')).toBeTruthy())
    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
    expect(/** @type {HTMLInputElement} */ (screen.getByLabelText('Amount')).value).toBe('25000')
    fireEvent.change(screen.getByLabelText('Amount'), { target: { value: '1500' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save hop' }))
    await waitFor(() =>
      expect(updateCaseCashoutHop).toHaveBeenCalledWith('CYB-1', 'h1', {
        from_party: 'Victim bank',
        to_party: 'Receiver UPI',
        amount: 1500,
        currency: 'INR',
        occurred_at: '2026-12-12T10:00:00+05:30',
        source_reference: 'row 1',
        from_person_id: null,
        to_person_id: null,
        from_node_id: null,
        to_node_id: null,
        previous_hop_id: null,
      }),
    )
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Edit cash-out hop' })).toBeNull())
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[0])
    expect(screen.getByText('Delete cash-out hop “Victim bank to Receiver UPI”? This cannot be undone.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))
    await waitFor(() => expect(deleteCaseCashoutHop).toHaveBeenCalledWith('CYB-1', 'h1'))
  })
})
