'use client'
import { useCallback, useEffect, useRef, useState } from 'react'
import { downloadEvidence, fetchCaseAuditTrail } from '../../lib/api'
import Badge from '../ui/Badge'
import Table from '../ui/Table'

/**
 * @typedef {Object} AuditEntry
 * @property {string} [payload_sha256]
 * @property {string} [prev_hash]
 * @property {string} [expected_prev_hash]
 * @property {string} [action]
 * @property {string} [actor_id]
 * @property {string} [role]
 * @property {string} [timestamp_utc]
 *
 * @typedef {Object} EvidenceRow
 * @property {string} [id]
 * @property {string} [filename]
 * @property {string} [sha256]
 * @property {number} [size_bytes]
 *
 * @typedef {Object} ServerChain
 * @property {boolean} verified
 * @property {number | null} [first_bad_index]
 * @property {number} [legacy_rows]
 * @property {boolean} [anchors_verified]
 * @property {number} [anchors_checked]
 */

/**
 * Chain-of-custody ledger. When the case view already loaded the trail it passes
 * it in, so one screen makes one fetch instead of three.
 *
 * The server seals each row and sends the digest it computed plus the
 * predecessor it expects (`expected_prev_hash`). The screen compares those two
 * server values; it does not recompute the digest in the browser, because a
 * browser check is not the custody authority.
 *
 * @param {Object} props
 * @param {string} props.caseId
 * @param {AuditEntry[]} [props.entries]
 * @param {EvidenceRow[]} [props.evidence]
 * @param {boolean} [props.loading]
 * @param {string} [props.error]
 * @param {ServerChain | null} [props.chain]
 * @param {() => Promise<unknown>} [props.onRefresh]
 */
export default function AuditTrailTable({ caseId, entries: controlledEntries, evidence: controlledEvidence, loading: controlledLoading, error: controlledError, chain: controlledChain, onRefresh }) {
  const controlled = Array.isArray(controlledEntries)
  const [ownEntries, setOwnEntries] = useState([])
  const [ownEvidence, setOwnEvidence] = useState([])
  const [ownChain, setOwnChain] = useState(/** @type {ServerChain | null} */ (null))
  const [ownLoading, setOwnLoading] = useState(false)
  const [ownError, setOwnError] = useState('')
  const [downloadError, setDownloadError] = useState('')

  const load = useCallback(async () => {
    if (controlled) {
      if (onRefresh) await onRefresh()
      return
    }
    if (!caseId) return
    setOwnLoading(true)
    setOwnError('')
    try {
      const data = await fetchCaseAuditTrail(caseId)
      setOwnEntries(data.entries || [])
      setOwnEvidence(data.evidence || [])
      setOwnChain(data.chain || null)
    } catch (e) {
      setOwnEntries([])
      setOwnEvidence([])
      setOwnChain(null)
      setOwnError(String(e instanceof Error ? e.message : e).slice(0, 120))
    } finally {
      setOwnLoading(false)
    }
  }, [caseId, controlled, onRefresh])

  // Keep the latest parent callback without re-running the auto-load effect on
  // every render; the parent passes a new function each time.
  const onRefreshRef = useRef(onRefresh)
  useEffect(() => { onRefreshRef.current = onRefresh })

  // Uncontrolled mode reads its own chain whenever the case changes.
  useEffect(() => {
    if (!controlled) load()
  }, [controlled, load])

  // Controlled mode also reads the chain on page open, so a parent that did not
  // fetch on mount never leaves the ledger at "No entries" until a click.
  useEffect(() => {
    if (!caseId || !controlled) return
    if (onRefreshRef.current) Promise.resolve(onRefreshRef.current()).catch(() => {})
  }, [caseId, controlled])

  const entries = controlled ? (controlledEntries || []) : ownEntries
  const evidence = controlled ? (controlledEvidence || []) : ownEvidence
  const loading = controlled ? Boolean(controlledLoading) : ownLoading
  const error = controlled ? (controlledError || '') : ownError
  const chain = controlled ? (controlledChain || null) : ownChain

  // P16-F02: chain_verified is the server verdict over the keyed chain and the
  // anchor table. The badge must not replace it with a browser link comparison.
  const verified = Boolean(chain?.verified) && entries.length > 0
  const serverBroken = chain && !chain.verified
  const brokenIndex = typeof chain?.first_bad_index === 'number' ? chain.first_bad_index : null
  const last = entries[entries.length - 1]

  // Save one exhibit from the authenticated download route, or show why the server refused.
  /** @param {EvidenceRow} e */
  async function download(e) {
    if (!e.id) return
    setDownloadError('')
    try {
      const blob = await downloadEvidence(caseId, e.id)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = e.filename || 'evidence'
      a.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setDownloadError(String(err instanceof Error ? err.message : err).slice(0, 160))
    }
  }

  function exportJson() {
    const blob = new Blob([JSON.stringify({ case_id: caseId, entries, evidence }, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${caseId}_audit.json`; a.click()
    URL.revokeObjectURL(url)
  }

  const badge = loading
    ? 'Reading the server chain…'
    : verified
      ? `[✓] SERVER CHAIN VERIFIED — ${entries.length} entries${chain?.legacy_rows ? ` (${chain.legacy_rows} legacy)` : ''}`
      : serverBroken
        ? brokenIndex !== null
          ? `[!] SERVER REPORTS A BROKEN CHAIN AT ENTRY #${brokenIndex + 1}`
          : '[!] SERVER REPORTS THE CHAIN OR ITS ANCHORS AS NOT VERIFIED'
        : error
          ? '[!] LEDGER UNREADABLE'
          : 'No entries'
  const badgeTone = verified ? 'ok' : serverBroken || error ? 'danger' : 'neutral'

  return (
    <div className="text-xs space-y-2">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="text-sm font-bold text-cyan">Chain-of-Custody Audit Ledger</div>
        <Badge tone={badgeTone}>{badge}</Badge>
      </div>

      {last && (
        <div className="border border-edge rounded p-2 space-y-1">
          <div className="text-slate-400">Latest anchor (server)</div>
          <div className="font-mono text-emerald-300 break-all">{last.payload_sha256}</div>
          <div className="text-slate-400">
            Anchors: {chain?.anchors_verified ? `${chain.anchors_checked} checked and verified` : 'not verified'}
          </div>
        </div>
      )}

      {entries.map((entry, i) => {
        const linkOk = !entry.expected_prev_hash || entry.prev_hash === entry.expected_prev_hash
        return (
          <div key={entry.payload_sha256 || i} className="border-b border-edge pb-2">
            <div className="text-slate-300 font-medium">{entry.action} — {entry.actor_id}</div>
            <div className="text-slate-400">{entry.timestamp_utc} UTC · {entry.role || 'role not recorded'}</div>
            <div className="text-slate-400 font-mono break-all">anchor: {entry.payload_sha256}</div>
            <div className="text-slate-400 font-mono break-all">prev: {entry.prev_hash}</div>
            {entry.expected_prev_hash && (
              <div className="text-slate-400 font-mono break-all">server expects: {entry.expected_prev_hash}</div>
            )}
            <div className={`text-xs ${linkOk ? 'text-emerald-400' : 'text-red-400'}`}>
              {linkOk ? '[✓] predecessor matches the server value' : '[!] predecessor does not match the server value'}
            </div>
          </div>
        )
      })}

      {!loading && entries.length === 0 && <div className="text-slate-400">No audit entries</div>}

      {evidence.length > 0 && (
        <div className="pt-1 space-y-1">
          <div className="text-slate-300 font-medium">{evidence.length} evidence object{evidence.length === 1 ? '' : 's'} on file</div>
          <Table columns={['File', 'SHA-256', 'Bytes', '']}>
            {evidence.map(e => (
              <tr key={e.id}>
                <td className="break-all">{e.filename}</td>
                <td className="font-mono break-all">{String(e.sha256 || '').slice(0, 16)}…</td>
                <td>{e.size_bytes ?? '?'}</td>
                <td className="whitespace-nowrap">
                  {e.id
                    ? <button type="button" onClick={() => download(e)} className="text-cyan underline text-xs">Download</button>
                    : '—'}
                </td>
              </tr>
            ))}
          </Table>
          {downloadError && <div role="alert" className="text-red-300 break-words">{downloadError}</div>}
        </div>
      )}

      <div className="flex gap-2 mt-2">
        <button onClick={load} disabled={loading} className="px-2 py-1 border border-edge rounded text-xs disabled:opacity-50">
          {loading ? 'Reading…' : 'Read Chain'}
        </button>
        <button onClick={exportJson} className="px-2 py-1 border border-edge rounded text-xs">Export Audit JSON</button>
      </div>

      <div className="text-xs text-slate-400 mt-1">
        Every value here is the server&apos;s. The badge shows the server&apos;s chain verdict, which checks the keyed chain and its independent anchors; the screen does not recompute the digest.
      </div>
    </div>
  )
}
