'use client'
import { useCallback, useEffect, useState } from 'react'
import { fetchCaseAuditTrail } from '../../lib/api'

// The server seals each row and sends the digest it computed plus the
// predecessor it expects (`expected_prev_hash`). The screen compares those two
// server values; it no longer recomputes the digest in the browser, because a
// browser check is not the custody authority.
export default function AuditTrailTable({ caseId }) {
  const [entries, setEntries] = useState([])
  const [evidence, setEvidence] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    if (!caseId) return
    setLoading(true)
    setError('')
    try {
      const data = await fetchCaseAuditTrail(caseId)
      setEntries(data.entries || [])
      setEvidence(data.evidence || [])
    } catch (e) {
      setEntries([])
      setEvidence([])
      setError(String(e?.message || e).slice(0, 120))
    } finally {
      setLoading(false)
    }
  }, [caseId])

  useEffect(() => { load() }, [load])

  const brokenAt = entries.findIndex(entry => entry.expected_prev_hash && entry.prev_hash !== entry.expected_prev_hash)
  const verified = entries.length > 0 && brokenAt === -1
  const last = entries[entries.length - 1]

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
      ? `[✓] SERVER CHAIN LINKS MATCH — ${entries.length} entries`
      : brokenAt >= 0
        ? `[!] SERVER REPORTS A BROKEN LINK AT ENTRY #${brokenAt + 1}`
        : error
          ? '[!] LEDGER UNREADABLE'
          : 'No entries'
  const badgeClass = verified ? 'text-emerald-400' : brokenAt >= 0 || error ? 'text-red-400' : 'text-slate-400'

  return (
    <div className="text-xs space-y-2">
      <div className="flex items-center justify-between">
        <div className="text-sm font-bold text-cyan">Chain-of-Custody Audit Ledger</div>
        {loading && <span className="text-slate-400">Loading...</span>}
      </div>

      {last && (
        <div className="border border-edge rounded p-2 space-y-1">
          <div className="text-slate-400">Latest anchor (server)</div>
          <div className="font-mono text-emerald-300 break-all">{last.payload_sha256}</div>
          <div className="text-slate-400">Anchor sequence: not returned by the API</div>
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

      {entries.length === 0 && !loading && <div className="text-slate-400">No audit entries</div>}

      {evidence.length > 0 && (
        <div className="pt-1">
          <div className="text-slate-300 font-medium">{evidence.length} evidence object{evidence.length === 1 ? '' : 's'} on file</div>
          {evidence.map(e => (
            <div key={e.id} className="text-slate-400 font-mono break-all text-xs">
              {e.filename} — {String(e.sha256 || '').slice(0, 16)}… — {e.size_bytes ?? '?'} bytes
            </div>
          ))}
        </div>
      )}

      <div className="flex gap-2 mt-2">
        <button onClick={load} disabled={loading} className="px-2 py-1 border border-edge rounded text-xs disabled:opacity-50">
          {loading ? 'Reading…' : 'Read Chain'}
        </button>
        <button onClick={exportJson} className="px-2 py-1 border border-edge rounded text-xs">Export Audit JSON</button>
      </div>

      <div className={`text-xs pt-2 border-t border-edge ${badgeClass}`}>
        {badge}
      </div>
      <div className="text-xs text-slate-400 mt-1">
        Every value here is the server&apos;s. The screen compares each row&apos;s stored predecessor with the predecessor the server says it computed; it does not recompute the digest.
      </div>
    </div>
  )
}
