'use client'
import { Fragment, useEffect, useState } from 'react'
import { fetchCaseCashoutHops, fetchCasePersons } from '../../lib/api'
import Card from '../ui/Card'
import Table from '../ui/Table'
import Badge from '../ui/Badge'
import EmptyState from '../ui/EmptyState'
import ErrorBanner from '../ErrorBanner'

/**
 * @typedef {{ id?: string, name?: string, role?: string, phones?: string[], upi_ids?: string[], bank_account?: string | null, ifsc?: string | null, fir_reference?: string | null, linked_node_ids?: string[] }} PersonRow
 * @typedef {{ id?: string, from_party?: string, to_party?: string, amount?: number | string, currency?: string, occurred_at?: string | null, source_reference?: string, previous_hop_id?: string | null }} HopRow
 * @typedef {{ hop_id?: string, reason?: string }} TrailBreak
 * @typedef {{ hops?: HopRow[], chain_linked?: boolean, breaks?: TrailBreak[], hop_count?: number }} Trail
 * @typedef {{ kind?: string, id?: string, field?: string, value?: unknown }} PatternEvidence
 * @typedef {{ id?: string, name?: string, weight?: number, description?: string, evidence?: PatternEvidence[] }} ScamPattern
 * @typedef {{ amount?: number | string, decimals?: number | null }} AssetTotal
 * @typedef {{ node_count?: number, scam_patterns?: ScamPattern[] }} MoneyTrailAnalysis
 */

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

// Read-only case view of the money-trail records: person records, the ordered
// cash-out trail, scam pattern matches and per-asset totals from the server.
/** @param {{ caseId: string, totals?: Record<string, AssetTotal> | null, analytics?: MoneyTrailAnalysis | null }} props */
export default function MoneyTrailPanel({ caseId, totals, analytics }) {
  const [persons, setPersons] = useState(/** @type {PersonRow[]} */ ([]))
  const [trail, setTrail] = useState(/** @type {Trail} */ ({}))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // Read person records and the cash-out trail together; one failed read shows
  // an error with Retry instead of an empty table.
  async function load() {
    setLoading(true)
    setError('')
    try {
      const [personsData, trailData] = await Promise.all([fetchCasePersons(caseId), fetchCaseCashoutHops(caseId)])
      setPersons(Array.isArray(personsData?.persons) ? personsData.persons : [])
      setTrail(trailData && typeof trailData === 'object' ? trailData : { hops: [], chain_linked: true, breaks: [] })
    } catch (err) {
      setError(String(/** @type {{ message?: string }} */ (err)?.message || err).slice(0, 160))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId])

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

  return (
    <div className="space-y-4 min-w-0">
      <Card title="Person records">
        <p className="text-xs text-slate-400 mb-2">Named suspects, mules, buyers and exchanges recorded in this case.</p>
        {persons.length === 0 ? (
          <EmptyState title="No person records" message="This case has no person records yet." />
        ) : (
          <Table
            columns={['Name', 'Role', 'Phone', 'UPI ID', 'Bank account', 'IFSC', 'FIR / complaint ref', 'Linked wallets']}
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
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <Card title="Cash-out trail">
        <p className="text-xs text-slate-400 mb-2">Fiat transfers in order, from the victim payment to the final cash-out.</p>
        {hops.length === 0 ? (
          <EmptyState title="No cash-out hops" message="This case has no fiat cash-out hops yet." />
        ) : (
          <>
            <div className="mb-2 text-xs">
              <Badge tone={trail.chain_linked === false ? 'warn' : 'ok'}>
                {trail.chain_linked === false ? 'Chain is not linked — break markers shown below' : 'Chain linked from victim to final cash-out'}
              </Badge>
            </div>
            <Table columns={['#', 'From', 'To', 'Amount', 'Date', 'Source reference', 'Link']} caption="Cash-out trail">
              {hops.map((hop, index) => {
                const hopId = String(hop.id || '')
                const breakReason = hopId ? breakByHop.get(hopId) : undefined
                return (
                  <Fragment key={hopId || index}>
                    {breakReason && (
                      <tr>
                        <td colSpan={7} className="text-amber-300">Chain break: {breakReason}</td>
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
                    </tr>
                  </Fragment>
                )
              })}
            </Table>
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
        <p className="text-xs text-slate-400 mb-2">Per-asset totals stored on the case. Amounts are not merged across assets.</p>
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
