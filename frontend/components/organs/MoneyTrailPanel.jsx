'use client'
import { Fragment, useEffect, useRef, useState } from 'react'
import {
  createCaseCashoutHop,
  createCasePerson,
  deleteCaseCashoutHop,
  deleteCasePerson,
  fetchCaseCashoutHops,
  fetchCasePersons,
  updateCaseCashoutHop,
  updateCasePerson,
} from '../../lib/api'
import Card from '../ui/Card'
import Table from '../ui/Table'
import Badge from '../ui/Badge'
import EmptyState from '../ui/EmptyState'
import Button from '../ui/Button'
import ErrorBanner from '../ErrorBanner'
import { useNarrowScreen } from '../../lib/useNarrowScreen'

/**
 * @typedef {{ id?: string, name?: string, role?: string, phones?: string[], upi_ids?: string[], bank_account?: string | null, ifsc?: string | null, fir_reference?: string | null, notes?: string | null, linked_node_ids?: string[] }} PersonRow
 * @typedef {{ id?: string, from_party?: string, to_party?: string, amount?: number | string, currency?: string, occurred_at?: string | null, source_reference?: string, from_node_id?: string | null, to_node_id?: string | null, from_person_id?: string | null, to_person_id?: string | null, previous_hop_id?: string | null }} HopRow
 * @typedef {{ id?: string, label?: string }} NodeOption
 * @typedef {{ hop_id?: string, reason?: string }} TrailBreak
 * @typedef {{ hops?: HopRow[], chain_linked?: boolean, breaks?: TrailBreak[], hop_count?: number }} Trail
 * @typedef {{ kind?: string, id?: string, field?: string, value?: unknown }} PatternEvidence
 * @typedef {{ id?: string, name?: string, weight?: number, description?: string, evidence?: PatternEvidence[] }} ScamPattern
 * @typedef {{ amount?: number | string, decimals?: number | null }} AssetTotal
 * @typedef {{ node_count?: number, scam_patterns?: ScamPattern[] }} MoneyTrailAnalysis
 * @typedef {{ name: string, role: string, phone: string, upi: string, bank_account: string, ifsc: string, fir_reference: string, notes: string }} PersonFormValues
 * @typedef {{ mode: 'add' | 'edit', id: string, values: PersonFormValues }} PersonForm
 * @typedef {{ from_party: string, to_party: string, amount: string, currency: string, occurred_at: string, source_reference: string, from_person_id: string, to_person_id: string, from_node_id: string, to_node_id: string, previous_hop_id: string }} HopFormValues
 * @typedef {{ mode: 'add' | 'edit', id: string, values: HopFormValues }} HopForm
 * @typedef {{ kind: 'person' | 'hop', id: string, label: string }} DeleteTarget
 */

// The API validates one of these four roles; the form offers the same list.
const PERSON_ROLES = ['suspect', 'mule', 'buyer', 'exchange']
const INPUT_CLASS = 'w-full min-w-0 bg-obsidian border border-edge rounded px-2 py-1.5 text-sm text-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan'
const EMPTY_PERSON = /** @type {PersonFormValues} */ ({ name: '', role: 'suspect', phone: '', upi: '', bank_account: '', ifsc: '', fir_reference: '', notes: '' })
const EMPTY_HOP = /** @type {HopFormValues} */ ({
  from_party: '',
  to_party: '',
  amount: '',
  currency: 'INR',
  occurred_at: '',
  source_reference: '',
  from_person_id: '',
  to_person_id: '',
  from_node_id: '',
  to_node_id: '',
  previous_hop_id: '',
})

// Keep only the last four characters of an account or IFSC code visible, so a
// table shared on screen does not expose the full bank identifier.
/** @param {string | null | undefined} value @returns {string} */
function maskLast4(value) {
  const text = String(value || '').trim()
  if (!text) return 'not recorded'
  return `••••${text.slice(-4)}`
}

// Join a stored list field for one table cell, or say the field is empty.
/** @param {string[] | null | undefined} values @returns {string} */
function listText(values) {
  const items = Array.isArray(values) ? values.filter(item => String(item || '').trim()) : []
  return items.length ? items.join(', ') : 'not recorded'
}

// Split a comma-separated form field into the string list the API expects.
/** @param {string} text @returns {string[]} */
function splitList(text) {
  return String(text || '')
    .split(',')
    .map(item => item.trim())
    .filter(Boolean)
}

// Show one amount with the decimals the server recorded for its asset.
/** @param {number | string | null | undefined} amount @param {number | null | undefined} decimals @returns {string} */
function formatAmount(amount, decimals) {
  const value = Number(amount)
  if (!Number.isFinite(value)) return 'not recorded'
  const digits = typeof decimals === 'number' && decimals >= 0 ? Math.min(decimals, 8) : 2
  return value.toLocaleString('en-IN', { maximumFractionDigits: digits })
}

// Name the exact field that made a scam pattern match, in plain words.
/** @param {PatternEvidence} item @returns {string} */
function evidenceText(item) {
  const kind = item.kind || 'row'
  const id = item.id || 'unknown id'
  const field = item.field || 'value'
  return `${kind} ${id}: ${field} = ${String(item.value ?? '')}`
}

// Turn a failing API call into one plain sentence for the form.
/** @param {unknown} err @returns {string} */
function errorText(err) {
  return String(/** @type {{ message?: string }} */ (err)?.message || err).slice(0, 220)
}

// Copy a stored person row into the form fields, with list values joined.
/** @param {PersonRow} row @returns {PersonFormValues} */
function personFormValues(row) {
  return {
    name: String(row.name || ''),
    role: String(row.role || 'suspect'),
    phone: listText(row.phones) === 'not recorded' ? '' : listText(row.phones),
    upi: listText(row.upi_ids) === 'not recorded' ? '' : listText(row.upi_ids),
    bank_account: String(row.bank_account || ''),
    ifsc: String(row.ifsc || ''),
    fir_reference: String(row.fir_reference || ''),
    notes: String(row.notes || ''),
  }
}

// Copy a stored hop row into the form fields, with the amount as typed text.
/** @param {HopRow} row @returns {HopFormValues} */
function hopFormValues(row) {
  return {
    from_party: String(row.from_party || ''),
    to_party: String(row.to_party || ''),
    amount: row.amount === null || row.amount === undefined ? '' : String(row.amount),
    currency: String(row.currency || 'INR'),
    occurred_at: String(row.occurred_at || ''),
    source_reference: String(row.source_reference || ''),
    from_person_id: String(row.from_person_id || ''),
    to_person_id: String(row.to_person_id || ''),
    from_node_id: String(row.from_node_id || ''),
    to_node_id: String(row.to_node_id || ''),
    previous_hop_id: String(row.previous_hop_id || ''),
  }
}

// Run the same limits the person API enforces before the request is sent.
/** @param {PersonFormValues} values @returns {string} */
function validatePerson(values) {
  const name = values.name.trim()
  if (!name) return 'Name is required.'
  if (name.length > 200) return 'Name must be 200 characters or less.'
  if (!PERSON_ROLES.includes(values.role)) return 'Role must be suspect, mule, buyer or exchange.'
  if (splitList(values.phone).length > 50) return 'Phone list can hold 50 numbers or less.'
  if (splitList(values.upi).length > 50) return 'UPI ID list can hold 50 ids or less.'
  if (values.bank_account.trim().length > 64) return 'Bank account must be 64 characters or less.'
  if (values.ifsc.trim().length > 20) return 'IFSC must be 20 characters or less.'
  if (values.fir_reference.trim().length > 200) return 'FIR or complaint reference must be 200 characters or less.'
  if (values.notes.length > 4000) return 'Notes must be 4000 characters or less.'
  return ''
}

// Run the same limits the hop API enforces before the request is sent.
/** @param {HopFormValues} values @returns {string} */
function validateHop(values) {
  const from = values.from_party.trim()
  const to = values.to_party.trim()
  const source = values.source_reference.trim()
  const currency = values.currency.trim()
  const amount = Number(values.amount.trim())
  if (!from) return 'From is required.'
  if (from.length > 200) return 'From must be 200 characters or less.'
  if (!to) return 'To is required.'
  if (to.length > 200) return 'To must be 200 characters or less.'
  if (!values.amount.trim() || !Number.isFinite(amount) || amount <= 0) return 'Amount must be a number greater than 0.'
  if (!currency) return 'Currency is required.'
  if (currency.length > 12) return 'Currency must be 12 characters or less.'
  if (values.occurred_at.trim().length > 40) return 'Date must be 40 characters or less.'
  if (!source) return 'Source reference is required.'
  if (source.length > 200) return 'Source reference must be 200 characters or less.'
  if (values.from_person_id.length > 64 || values.to_person_id.length > 64) return 'Person link must be 64 characters or less.'
  if (values.from_node_id.trim().length > 200 || values.to_node_id.trim().length > 200) return 'Node link must be 200 characters or less.'
  if (values.previous_hop_id.length > 64) return 'Previous hop must be 64 characters or less.'
  return ''
}

// Return focus to the button that opened the form, or to a named fallback when
// that row button was redrawn after a save.
/** @param {HTMLElement | null} opener @param {string} fallbackId */
function focusAfterClose(opener, fallbackId) {
  if (opener && opener.isConnected && typeof opener.focus === 'function') {
    opener.focus()
    return
  }
  const fallback = typeof document !== 'undefined' ? document.getElementById(fallbackId) : null
  if (fallback && typeof fallback.focus === 'function') fallback.focus()
}

// Build the person request body from the form fields; empty optional fields
// become null so an edit can clear a wrong value.
/** @param {PersonFormValues} values @returns {Record<string, unknown>} */
function personPayload(values) {
  return {
    name: values.name.trim(),
    role: values.role,
    phones: splitList(values.phone),
    upi_ids: splitList(values.upi),
    bank_account: values.bank_account.trim() || null,
    ifsc: values.ifsc.trim() || null,
    fir_reference: values.fir_reference.trim() || null,
    notes: values.notes.trim() || null,
  }
}

// Build the hop request body from the form fields; optional links stay null
// when no option is chosen.
/** @param {HopFormValues} values @returns {Record<string, unknown>} */
function hopPayload(values) {
  return {
    from_party: values.from_party.trim(),
    to_party: values.to_party.trim(),
    amount: Number(values.amount.trim()),
    currency: values.currency.trim().toUpperCase(),
    occurred_at: values.occurred_at.trim() || null,
    source_reference: values.source_reference.trim(),
    from_person_id: values.from_person_id || null,
    to_person_id: values.to_person_id || null,
    from_node_id: values.from_node_id.trim() || null,
    to_node_id: values.to_node_id.trim() || null,
    previous_hop_id: values.previous_hop_id || null,
  }
}

/**
 * Case view of the money-trail records: person records, the ordered cash-out
 * trail, scam pattern matches and per-asset totals from the server, with inline
 * add, edit and delete for person records and cash-out hops.
 * @param {{ caseId: string, totals?: Record<string, AssetTotal> | null, analytics?: MoneyTrailAnalysis | null, nodes?: NodeOption[], onCaseChanged?: () => void | Promise<void> }} props
 */
export default function MoneyTrailPanel({ caseId, totals, analytics, nodes = [], onCaseChanged }) {
  const [persons, setPersons] = useState(/** @type {PersonRow[]} */ ([]))
  const [trail, setTrail] = useState(/** @type {Trail} */ ({}))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [personForm, setPersonForm] = useState(/** @type {PersonForm | null} */ (null))
  const [hopForm, setHopForm] = useState(/** @type {HopForm | null} */ (null))
  const [deleteTarget, setDeleteTarget] = useState(/** @type {DeleteTarget | null} */ (null))
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const narrow = useNarrowScreen()
  const personOpener = useRef(/** @type {HTMLElement | null} */ (null))
  const hopOpener = useRef(/** @type {HTMLElement | null} */ (null))
  const personFallback = useRef('money-trail-add-person')
  const hopFallback = useRef('money-trail-add-hop')
  const personWasOpen = useRef(false)
  const hopWasOpen = useRef(false)

  // Read person records and the cash-out trail together; one failed read shows
  // an error with Retry instead of an empty table. A silent reload keeps the
  // current rows on screen while a save refreshes them.
  /** @param {boolean} [showSpinner] */
  async function load(showSpinner = true) {
    if (showSpinner) setLoading(true)
    setError('')
    try {
      const [personsData, trailData] = await Promise.all([fetchCasePersons(caseId), fetchCaseCashoutHops(caseId)])
      setPersons(Array.isArray(personsData?.persons) ? personsData.persons : [])
      setTrail(trailData && typeof trailData === 'object' ? trailData : { hops: [], chain_linked: true, breaks: [] })
    } catch (err) {
      setError(errorText(err).slice(0, 160))
    } finally {
      if (showSpinner) setLoading(false)
    }
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId])

  // Remember which button opened a form, so focus can return there on close.
  /** @param {import('react').MutableRefObject<HTMLElement | null>} target */
  function rememberOpener(target) {
    target.current = typeof document !== 'undefined' && document.activeElement instanceof HTMLElement ? document.activeElement : null
  }

  // Open the person form for a new record and clear the last action message.
  function openAddPerson() {
    rememberOpener(personOpener)
    personFallback.current = 'money-trail-add-person'
    setActionError('')
    setDeleteTarget(null)
    setPersonForm({ mode: 'add', id: '', values: { ...EMPTY_PERSON } })
  }

  // Open the person form for one existing record.
  /** @param {PersonRow} person */
  function openEditPerson(person) {
    rememberOpener(personOpener)
    personFallback.current = person.id ? `person-edit-${person.id}` : 'money-trail-add-person'
    setActionError('')
    setDeleteTarget(null)
    setPersonForm({ mode: 'edit', id: String(person.id || ''), values: personFormValues(person) })
  }

  // Open the hop form for a new record and clear the last action message.
  function openAddHop() {
    rememberOpener(hopOpener)
    hopFallback.current = 'money-trail-add-hop'
    setActionError('')
    setDeleteTarget(null)
    setHopForm({ mode: 'add', id: '', values: { ...EMPTY_HOP } })
  }

  // Open the hop form for one existing hop.
  /** @param {HopRow} hop */
  function openEditHop(hop) {
    rememberOpener(hopOpener)
    hopFallback.current = hop.id ? `hop-edit-${hop.id}` : 'money-trail-add-hop'
    setActionError('')
    setDeleteTarget(null)
    setHopForm({ mode: 'edit', id: String(hop.id || ''), values: hopFormValues(hop) })
  }

  // Move focus to the first field when a form opens, so a keyboard user lands
  // inside it instead of on the disabled button that opened it.
  const personFormKey = personForm ? `${personForm.mode}:${personForm.id}` : ''
  useEffect(() => {
    if (!personFormKey) return
    const field = typeof document !== 'undefined' ? document.getElementById('person-name') : null
    if (field && typeof field.focus === 'function') field.focus()
  }, [personFormKey])

  // The hop form opens on its From field for the same reason.
  const hopFormKey = hopForm ? `${hopForm.mode}:${hopForm.id}` : ''
  useEffect(() => {
    if (!hopFormKey) return
    const field = typeof document !== 'undefined' ? document.getElementById('hop-from') : null
    if (field && typeof field.focus === 'function') field.focus()
  }, [hopFormKey])

  // Escape closes the open inline form unless a save is already in flight.
  useEffect(() => {
    if (!personForm && !hopForm) return
    /** @param {KeyboardEvent} event */
    const onKey = event => {
      if (event.key !== 'Escape' || busy) return
      if (personForm) setPersonForm(null)
      else setHopForm(null)
      setActionError('')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [personForm, hopForm, busy])

  // After the person form closes, by Cancel, Escape or a save, return focus to
  // the button that opened it.
  useEffect(() => {
    if (personForm) {
      personWasOpen.current = true
      return
    }
    if (!personWasOpen.current) return
    personWasOpen.current = false
    focusAfterClose(personOpener.current, personFallback.current)
    personOpener.current = null
  }, [personForm])

  // After the hop form closes, return focus to the button that opened it.
  useEffect(() => {
    if (hopForm) {
      hopWasOpen.current = true
      return
    }
    if (!hopWasOpen.current) return
    hopWasOpen.current = false
    focusAfterClose(hopOpener.current, hopFallback.current)
    hopOpener.current = null
  }, [hopForm])

  // Update one person form field without rebuilding the whole form state.
  /** @param {Partial<PersonFormValues>} patch */
  function patchPersonForm(patch) {
    setPersonForm(prev => (prev ? { ...prev, values: { ...prev.values, ...patch } } : prev))
  }

  // Update one hop form field without rebuilding the whole form state.
  /** @param {Partial<HopFormValues>} patch */
  function patchHopForm(patch) {
    setHopForm(prev => (prev ? { ...prev, values: { ...prev.values, ...patch } } : prev))
  }

  // Save one person record, then reload the trail and ask the page for fresh totals.
  /** @param {import('react').FormEvent<HTMLFormElement>} event */
  async function savePerson(event) {
    event.preventDefault()
    if (!personForm) return
    const message = validatePerson(personForm.values)
    if (message) {
      setActionError(message)
      return
    }
    setBusy(true)
    setActionError('')
    try {
      const payload = personPayload(personForm.values)
      if (personForm.mode === 'edit') await updateCasePerson(caseId, personForm.id, payload)
      else await createCasePerson(caseId, payload)
      setPersonForm(null)
      await load(false)
      if (onCaseChanged) await onCaseChanged()
    } catch (err) {
      setActionError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  // Save one cash-out hop, then reload the trail and ask the page for fresh totals.
  /** @param {import('react').FormEvent<HTMLFormElement>} event */
  async function saveHop(event) {
    event.preventDefault()
    if (!hopForm) return
    const message = validateHop(hopForm.values)
    if (message) {
      setActionError(message)
      return
    }
    setBusy(true)
    setActionError('')
    try {
      const payload = hopPayload(hopForm.values)
      if (hopForm.mode === 'edit') await updateCaseCashoutHop(caseId, hopForm.id, payload)
      else await createCaseCashoutHop(caseId, payload)
      setHopForm(null)
      await load(false)
      if (onCaseChanged) await onCaseChanged()
    } catch (err) {
      setActionError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  // Ask the officer to confirm deletion of one person record.
  /** @param {PersonRow} person */
  function askDeletePerson(person) {
    setActionError('')
    setPersonForm(null)
    setDeleteTarget({ kind: 'person', id: String(person.id || ''), label: String(person.name || 'this record') })
  }

  // Ask the officer to confirm deletion of one cash-out hop.
  /** @param {HopRow} hop */
  function askDeleteHop(hop) {
    setActionError('')
    setHopForm(null)
    setDeleteTarget({ kind: 'hop', id: String(hop.id || ''), label: `${hop.from_party || 'not recorded'} to ${hop.to_party || 'not recorded'}` })
  }

  // Delete the record the officer confirmed, then reload the trail and totals.
  async function confirmDelete() {
    if (!deleteTarget) return
    setBusy(true)
    setActionError('')
    try {
      if (deleteTarget.kind === 'person') await deleteCasePerson(caseId, deleteTarget.id)
      else await deleteCaseCashoutHop(caseId, deleteTarget.id)
      setDeleteTarget(null)
      await load(false)
      if (onCaseChanged) await onCaseChanged()
    } catch (err) {
      setActionError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  if (loading) {
    return (
      <Card title="Money trail">
        <div className="text-sm text-slate-400">Loading money trail…</div>
      </Card>
    )
  }

  if (error) {
    return (
      <Card title="Money trail">
        <ErrorBanner title="Money trail could not be loaded" message={error} onRetry={load} />
      </Card>
    )
  }

  const hops = Array.isArray(trail.hops) ? trail.hops : []
  const breaks = Array.isArray(trail.breaks) ? trail.breaks : []
  const breakByHop = new Map(breaks.filter(item => item.hop_id).map(item => [String(item.hop_id), String(item.reason || 'the chain link is missing')]))
  const scamPatterns = Array.isArray(analytics?.scam_patterns) ? analytics.scam_patterns : []
  const totalsMap = totals && typeof totals === 'object' ? totals : {}
  const assetRows = Object.entries(totalsMap).filter(([, entry]) => entry && typeof entry === 'object')
  const hasOpenPersonForm = Boolean(personForm) && deleteTarget === null
  const hasOpenHopForm = Boolean(hopForm) && deleteTarget === null

  return (
    <div className="space-y-4 min-w-0">
      <Card
        title="Person records"
        actions={<Button id="money-trail-add-person" variant="secondary" onClick={openAddPerson} disabled={busy || hasOpenPersonForm}>Add person</Button>}
      >
        <p className="text-xs text-slate-400 mb-2">Named suspects, mules, buyers and exchanges recorded in this case.</p>

        {deleteTarget?.kind === 'person' && (
          <div className="mb-3 border border-amber-700 bg-amber-900/30 rounded p-2 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-amber-200 break-words">Delete person record “{deleteTarget.label}”? This cannot be undone.</span>
            <button type="button" onClick={confirmDelete} disabled={busy} className="min-h-[32px] px-2 py-1 bg-red-600 text-white rounded">
              {busy ? 'Deleting…' : 'Confirm delete'}
            </button>
            <button type="button" onClick={() => { setDeleteTarget(null); setActionError('') }} disabled={busy} className="min-h-[32px] px-2 py-1 border border-edge rounded">
              Cancel
            </button>
          </div>
        )}

        {hasOpenPersonForm && personForm && (
          <form onSubmit={savePerson} className="border border-edge rounded p-3 mb-3 space-y-3" aria-label={personForm.mode === 'edit' ? 'Edit person record' : 'Add person record'}>
            <div className="text-xs font-semibold text-cyan">{personForm.mode === 'edit' ? 'Edit person record' : 'Add person record'}</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label htmlFor="person-name" className="block text-xs text-slate-400">
                Name
                <input id="person-name" className={`${INPUT_CLASS} mt-1`} value={personForm.values.name} onChange={e => patchPersonForm({ name: e.target.value })} />
              </label>
              <label htmlFor="person-role" className="block text-xs text-slate-400">
                Role
                <select id="person-role" className={`${INPUT_CLASS} mt-1`} value={personForm.values.role} onChange={e => patchPersonForm({ role: e.target.value })}>
                  {PERSON_ROLES.map(role => <option key={role} value={role}>{role}</option>)}
                </select>
              </label>
              <label htmlFor="person-phone" className="block text-xs text-slate-400">
                Phone (comma separated)
                <input id="person-phone" className={`${INPUT_CLASS} mt-1`} value={personForm.values.phone} onChange={e => patchPersonForm({ phone: e.target.value })} />
              </label>
              <label htmlFor="person-upi" className="block text-xs text-slate-400">
                UPI ID (comma separated)
                <input id="person-upi" className={`${INPUT_CLASS} mt-1`} value={personForm.values.upi} onChange={e => patchPersonForm({ upi: e.target.value })} />
              </label>
              <label htmlFor="person-bank-account" className="block text-xs text-slate-400">
                Bank account
                <input id="person-bank-account" className={`${INPUT_CLASS} mt-1 font-mono`} value={personForm.values.bank_account} onChange={e => patchPersonForm({ bank_account: e.target.value })} />
              </label>
              <label htmlFor="person-ifsc" className="block text-xs text-slate-400">
                IFSC
                <input id="person-ifsc" className={`${INPUT_CLASS} mt-1 font-mono`} value={personForm.values.ifsc} onChange={e => patchPersonForm({ ifsc: e.target.value })} />
              </label>
              <label htmlFor="person-fir" className="block text-xs text-slate-400 sm:col-span-2">
                FIR or complaint reference
                <input id="person-fir" className={`${INPUT_CLASS} mt-1`} value={personForm.values.fir_reference} onChange={e => patchPersonForm({ fir_reference: e.target.value })} />
              </label>
              <label htmlFor="person-notes" className="block text-xs text-slate-400 sm:col-span-2">
                Notes
                <textarea id="person-notes" rows={2} className={`${INPUT_CLASS} mt-1`} value={personForm.values.notes} onChange={e => patchPersonForm({ notes: e.target.value })} />
              </label>
            </div>
            {actionError && <ErrorBanner title="Person record was not saved" message={actionError} />}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save person'}</Button>
              <Button variant="secondary" onClick={() => { setPersonForm(null); setActionError('') }} disabled={busy}>Cancel</Button>
            </div>
          </form>
        )}

        {persons.length === 0 ? (
          <EmptyState title="No person records" message="This case has no person records yet." />
        ) : narrow ? (
          <ul className="space-y-2" aria-label="Person records">
            {persons.map((person, index) => (
              <li key={person.id || index} className="border border-edge rounded p-2 text-xs space-y-1">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-100 break-words">{person.name || 'not recorded'}</div>
                    <div className="text-slate-400">Role: {person.role || 'not recorded'}</div>
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <button id={person.id ? `person-edit-${person.id}` : undefined} type="button" className="text-cyan underline text-xs min-h-[28px]" onClick={() => openEditPerson(person)} disabled={busy}>Edit</button>
                    <button type="button" className="text-red-300 underline text-xs min-h-[28px]" onClick={() => askDeletePerson(person)} disabled={busy}>Delete</button>
                  </div>
                </div>
                <div className="break-words"><span className="text-slate-400">Phone: </span>{listText(person.phones)}</div>
                <div className="break-words"><span className="text-slate-400">UPI ID: </span>{listText(person.upi_ids)}</div>
                <div className="break-words"><span className="text-slate-400">Bank account: </span><span className="font-mono">{maskLast4(person.bank_account)}</span></div>
                <div className="break-words"><span className="text-slate-400">IFSC: </span><span className="font-mono">{maskLast4(person.ifsc)}</span></div>
                <div className="break-words"><span className="text-slate-400">FIR / complaint ref: </span>{person.fir_reference || 'not recorded'}</div>
                <div><span className="text-slate-400">Linked wallets: </span>{Array.isArray(person.linked_node_ids) ? person.linked_node_ids.length : 0}</div>
              </li>
            ))}
          </ul>
        ) : (
          <Table
            columns={['Name', 'Role', 'Phone', 'UPI ID', 'Bank account', 'IFSC', 'FIR / complaint ref', 'Linked wallets', 'Actions']}
            caption="Person records"
          >
            {persons.map((person, index) => (
              <tr key={person.id || index}>
                <td>{person.name || 'not recorded'}</td>
                <td>{person.role || 'not recorded'}</td>
                <td>{listText(person.phones)}</td>
                <td className="break-words">{listText(person.upi_ids)}</td>
                <td className="whitespace-nowrap font-mono">{maskLast4(person.bank_account)}</td>
                <td className="whitespace-nowrap font-mono">{maskLast4(person.ifsc)}</td>
                <td className="break-words">{person.fir_reference || 'not recorded'}</td>
                <td>{Array.isArray(person.linked_node_ids) ? person.linked_node_ids.length : 0}</td>
                <td className="whitespace-nowrap">
                  <button id={person.id ? `person-edit-${person.id}` : undefined} type="button" className="text-cyan underline text-xs min-h-[28px] pr-2" onClick={() => openEditPerson(person)} disabled={busy}>Edit</button>
                  <button type="button" className="text-red-300 underline text-xs min-h-[28px]" onClick={() => askDeletePerson(person)} disabled={busy}>Delete</button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <Card
        title="Cash-out trail"
        actions={<Button id="money-trail-add-hop" variant="secondary" onClick={openAddHop} disabled={busy || hasOpenHopForm}>Add hop</Button>}
      >
        <p className="text-xs text-slate-400 mb-2">Fiat transfers in order, from the victim payment to the final cash-out. Hop amounts are claimed by the source until verified against a bank-signed document or the bank reply.</p>

        {deleteTarget?.kind === 'hop' && (
          <div className="mb-3 border border-amber-700 bg-amber-900/30 rounded p-2 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-amber-200 break-words">Delete cash-out hop “{deleteTarget.label}”? This cannot be undone.</span>
            <button type="button" onClick={confirmDelete} disabled={busy} className="min-h-[32px] px-2 py-1 bg-red-600 text-white rounded">
              {busy ? 'Deleting…' : 'Confirm delete'}
            </button>
            <button type="button" onClick={() => { setDeleteTarget(null); setActionError('') }} disabled={busy} className="min-h-[32px] px-2 py-1 border border-edge rounded">
              Cancel
            </button>
          </div>
        )}

        {hasOpenHopForm && hopForm && (
          <form onSubmit={saveHop} className="border border-edge rounded p-3 mb-3 space-y-3" aria-label={hopForm.mode === 'edit' ? 'Edit cash-out hop' : 'Add cash-out hop'}>
            <div className="text-xs font-semibold text-cyan">{hopForm.mode === 'edit' ? 'Edit cash-out hop' : 'Add cash-out hop'}</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label htmlFor="hop-from" className="block text-xs text-slate-400">
                From
                <input id="hop-from" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.from_party} onChange={e => patchHopForm({ from_party: e.target.value })} />
              </label>
              <label htmlFor="hop-to" className="block text-xs text-slate-400">
                To
                <input id="hop-to" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.to_party} onChange={e => patchHopForm({ to_party: e.target.value })} />
              </label>
              <label htmlFor="hop-amount" className="block text-xs text-slate-400">
                Amount
                <input id="hop-amount" inputMode="decimal" className={`${INPUT_CLASS} mt-1 font-mono`} value={hopForm.values.amount} onChange={e => patchHopForm({ amount: e.target.value })} />
              </label>
              <label htmlFor="hop-currency" className="block text-xs text-slate-400">
                Currency
                <input id="hop-currency" className={`${INPUT_CLASS} mt-1 font-mono`} value={hopForm.values.currency} onChange={e => patchHopForm({ currency: e.target.value })} />
              </label>
              <label htmlFor="hop-date" className="block text-xs text-slate-400">
                Date and time (ISO with zone, for example 2026-12-12T10:00:00+05:30)
                <input id="hop-date" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.occurred_at} onChange={e => patchHopForm({ occurred_at: e.target.value })} />
              </label>
              <label htmlFor="hop-source" className="block text-xs text-slate-400">
                Source reference
                <input id="hop-source" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.source_reference} onChange={e => patchHopForm({ source_reference: e.target.value })} />
              </label>
              <label htmlFor="hop-from-person" className="block text-xs text-slate-400">
                From person (optional)
                <select id="hop-from-person" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.from_person_id} onChange={e => patchHopForm({ from_person_id: e.target.value })}>
                  <option value="">No person link</option>
                  {persons.map((person, index) => (
                    <option key={person.id || index} value={String(person.id || '')}>{person.name || person.id || 'Unnamed person'}</option>
                  ))}
                </select>
              </label>
              <label htmlFor="hop-to-person" className="block text-xs text-slate-400">
                To person (optional)
                <select id="hop-to-person" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.to_person_id} onChange={e => patchHopForm({ to_person_id: e.target.value })}>
                  <option value="">No person link</option>
                  {persons.map((person, index) => (
                    <option key={person.id || index} value={String(person.id || '')}>{person.name || person.id || 'Unnamed person'}</option>
                  ))}
                </select>
              </label>
              <label htmlFor="hop-from-node" className="block text-xs text-slate-400">
                From node (optional)
                <select id="hop-from-node" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.from_node_id} onChange={e => patchHopForm({ from_node_id: e.target.value })}>
                  <option value="">No node link</option>
                  {nodes.map(node => (
                    <option key={node.id} value={String(node.id || '')}>{node.label ? `${node.id} — ${node.label}` : String(node.id || '')}</option>
                  ))}
                </select>
              </label>
              <label htmlFor="hop-to-node" className="block text-xs text-slate-400">
                To node (optional)
                <select id="hop-to-node" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.to_node_id} onChange={e => patchHopForm({ to_node_id: e.target.value })}>
                  <option value="">No node link</option>
                  {nodes.map(node => (
                    <option key={node.id} value={String(node.id || '')}>{node.label ? `${node.id} — ${node.label}` : String(node.id || '')}</option>
                  ))}
                </select>
              </label>
              <label htmlFor="hop-previous" className="block text-xs text-slate-400 sm:col-span-2">
                Previous hop (optional)
                <select id="hop-previous" className={`${INPUT_CLASS} mt-1`} value={hopForm.values.previous_hop_id} onChange={e => patchHopForm({ previous_hop_id: e.target.value })}>
                  <option value="">Starts the trail</option>
                  {hopForm.values.previous_hop_id && !hops.some(hop => String(hop.id || '') === hopForm.values.previous_hop_id) && (
                    <option value={hopForm.values.previous_hop_id}>{hopForm.values.previous_hop_id} (not found in this case)</option>
                  )}
                  {hops
                    .filter(hop => String(hop.id || '') !== hopForm.id)
                    .map((hop, index) => (
                      <option key={hop.id || index} value={String(hop.id || '')}>
                        {index + 1}. {hop.from_party || 'not recorded'} → {hop.to_party || 'not recorded'}
                      </option>
                    ))}
                </select>
              </label>
            </div>
            {actionError && <ErrorBanner title="Cash-out hop was not saved" message={actionError} />}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>{busy ? 'Saving…' : 'Save hop'}</Button>
              <Button variant="secondary" onClick={() => { setHopForm(null); setActionError('') }} disabled={busy}>Cancel</Button>
            </div>
          </form>
        )}

        {hops.length === 0 ? (
          <EmptyState title="No cash-out hops" message="This case has no fiat cash-out hops yet." />
        ) : (
          <>
            <div className="mb-2 text-xs">
              <Badge tone={trail.chain_linked === false ? 'warn' : 'ok'}>
                {trail.chain_linked === false ? 'Chain is not linked — break markers shown below' : 'Chain linked from victim to final cash-out'}
              </Badge>
            </div>
            {narrow ? (
              <ul className="space-y-2" aria-label="Cash-out trail">
                {hops.map((hop, index) => {
                  const hopId = String(hop.id || '')
                  const breakReason = hopId ? breakByHop.get(hopId) : undefined
                  return (
                    <li key={hopId || index} className="border border-edge rounded p-2 text-xs space-y-1">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold text-slate-100 break-words">{index + 1}. {hop.from_party || 'not recorded'} → {hop.to_party || 'not recorded'}</div>
                          <div className="font-mono text-slate-200">{formatAmount(hop.amount, 6)} {hop.currency || ''}</div>
                        </div>
                        <div className="flex shrink-0 gap-2">
                          <button id={hop.id ? `hop-edit-${hop.id}` : undefined} type="button" className="text-cyan underline text-xs min-h-[28px]" onClick={() => openEditHop(hop)} disabled={busy}>Edit</button>
                          <button type="button" className="text-red-300 underline text-xs min-h-[28px]" onClick={() => askDeleteHop(hop)} disabled={busy}>Delete</button>
                        </div>
                      </div>
                      {breakReason && <div className="text-amber-300 break-words">Chain break: {breakReason}</div>}
                      <div className="break-words"><span className="text-slate-400">Date: </span>{hop.occurred_at || 'not recorded'}</div>
                      <div className="break-words"><span className="text-slate-400">Source reference: </span>{hop.source_reference || 'not recorded'}</div>
                      <div><span className="text-slate-400">Link: </span>{hop.previous_hop_id ? (breakReason ? 'break' : 'linked to previous hop') : 'starts the trail'}</div>
                    </li>
                  )
                })}
              </ul>
            ) : (
              <Table columns={['#', 'From', 'To', 'Amount', 'Date', 'Source reference', 'Link', 'Actions']} caption="Cash-out trail">
                {hops.map((hop, index) => {
                  const hopId = String(hop.id || '')
                  const breakReason = hopId ? breakByHop.get(hopId) : undefined
                  return (
                    <Fragment key={hopId || index}>
                      {breakReason && (
                        <tr>
                          <td colSpan={8} className="text-amber-300">Chain break: {breakReason}</td>
                        </tr>
                      )}
                      <tr>
                        <td>{index + 1}</td>
                        <td>{hop.from_party || 'not recorded'}</td>
                        <td>{hop.to_party || 'not recorded'}</td>
                        <td className="whitespace-nowrap font-mono">{formatAmount(hop.amount, 6)} {hop.currency || ''}</td>
                        <td className="whitespace-nowrap">{hop.occurred_at || 'not recorded'}</td>
                        <td className="break-words">{hop.source_reference || 'not recorded'}</td>
                        <td>{hop.previous_hop_id ? (breakReason ? 'break' : 'linked to previous hop') : 'starts the trail'}</td>
                        <td className="whitespace-nowrap">
                          <button id={hop.id ? `hop-edit-${hop.id}` : undefined} type="button" className="text-cyan underline text-xs min-h-[28px] pr-2" onClick={() => openEditHop(hop)} disabled={busy}>Edit</button>
                          <button type="button" className="text-red-300 underline text-xs min-h-[28px]" onClick={() => askDeleteHop(hop)} disabled={busy}>Delete</button>
                        </td>
                      </tr>
                    </Fragment>
                  )
                })}
              </Table>
            )}
          </>
        )}
      </Card>

      <Card title="Scam pattern matches">
        <p className="text-xs text-amber-300 mb-2">These are investigative leads only. They cannot decide the score alone.</p>
        {!analytics ? (
          <EmptyState title="Scam pattern matches are not available" message="The case analysis did not load, so no pattern matches are shown." />
        ) : scamPatterns.length === 0 ? (
          <EmptyState title="No scam pattern matched this case" message="No known scam pattern has the evidence it needs in this case." />
        ) : (
          <ul className="space-y-2 text-xs">
            {scamPatterns.map((pattern, index) => (
              <li key={pattern.id || index} className="border border-edge rounded p-2 space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-semibold text-slate-100">{pattern.name || pattern.id || 'Unnamed pattern'}</span>
                  <Badge tone="info">weight {Number(pattern.weight) || 0}</Badge>
                </div>
                {pattern.description && <div className="text-slate-400">{pattern.description}</div>}
                <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                  {(Array.isArray(pattern.evidence) ? pattern.evidence : []).map((item, itemIndex) => (
                    <li key={itemIndex} className="break-words">{evidenceText(item)}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Asset totals">
        <p className="text-xs text-slate-400 mb-2">Per-asset totals stored on the case. Amounts are not merged across assets. Totals include amounts claimed by victim until verified against a bank-signed document or the bank reply.</p>
        {assetRows.length === 0 ? (
          <EmptyState title="No asset totals" message="This case has no stored asset totals yet." />
        ) : (
          <Table columns={['Asset', 'Amount', 'Decimals']} caption="Per-asset totals">
            {assetRows.map(([asset, entry]) => (
              <tr key={asset}>
                <td>{asset}</td>
                <td className="whitespace-nowrap font-mono">{formatAmount(entry.amount, entry.decimals)}</td>
                <td>{typeof entry.decimals === 'number' ? entry.decimals : 'not recorded'}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  )
}
