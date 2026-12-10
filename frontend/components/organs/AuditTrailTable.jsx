'use client'
import { useCallback, useEffect, useState } from 'react'
import { fetchCaseAuditTrail } from '../../lib/api'
import { verifyChain } from '../../lib/chain'

export default function AuditTrailTable({ caseId }) {
  const [entries, setEntries] = useState([])
  const [evidence, setEvidence] = useState([])
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    if (!caseId) return
    setLoading(true)
    setError('')
    try {
      const data = await fetchCaseAuditTrail(caseId)
      const list = data.entries || []
      setEntries(list)
      setEvidence(data.evidence || [])
      setResult(await verifyChain(list))
    } catch (e) {
      setEntries([])
      setEvidence([])
      setResult(null)
      setError(String(e?.message || e).slice(0, 120))
    } finally {
      setLoading(false)
    }
  }, [caseId])

  useEffect(() => { load() }, [load])

  function exportJson() {
    const blob = new Blob([JSON.stringify({ case_id: caseId, entries, evidence }, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${caseId}_audit.json`; a.click()
    URL.revokeObjectURL(url)
  }

  const verified = Boolean(result?.ok)
  const broken = Boolean(result && !result.ok)
  const badge = loading
    ? 'Recomputing chain…'
    : verified
      ? `[✓] SERVER CHAIN RECOMPUTED — ${result.count} entries`
      : broken
        ? `[!] CHAIN BROKEN AT ENTRY #${result.index + 1}`
        : error
          ? '[!] LEDGER UNREADABLE'
          : 'No entries'
  const badgeClass = verified ? 'text-emerald-400' : broken || error ? 'text-red-400' : 'text-slate-400'

  return (
    <div className="text-xs space-y-2">
      <div className="flex items-center justify-between">
        <div className="text-sm font-bold text-cyan">Chain-of-Custody Audit Ledger</div>
        {loading && <span className="text-slate-400">Loading...</span>}
      </div>

      {entries.map((entry, i) => {
        const entryOk = verified || (broken && i < result.index)
        return (
          <div key={entry.payload_sha256 || i} className="border-b border-edge pb-2">
            <div className="text-slate-300 font-medium">{entry.action} — {entry.actor_id}</div>
            <div className="text-slate-400">{entry.timestamp_utc} UTC · {entry.role || 'role not recorded'}</div>
            <div className="text-slate-400 font-mono break-all">hash: {String(entry.payload_sha256 || '').slice(0, 24)}…</div>
            <div className="text-slate-400 font-mono break-all">prev: {String(entry.prev_hash || '').slice(0, 24)}…</div>
            <div className={`text-[10px] ${entryOk ? 'text-emerald-400' : 'text-red-400'}`}>
              {entryOk ? '[✓] digest recomputed, link matches' : '[!] digest or link mismatch'}
            </div>
          </div>
        )
      })}

      {entries.length === 0 && !loading && <div className="text-slate-400">No audit entries</div>}

      {evidence.length > 0 && (
        <div className="pt-1">
          <div className="text-slate-300 font-medium">{evidence.length} evidence object{evidence.length === 1 ? '' : 's'} on file</div>
          {evidence.map(e => (
            <div key={e.id} className="text-slate-400 font-mono break-all text-[10px]">
              {e.filename} — {String(e.sha256 || '').slice(0, 16)}… — {e.size_bytes ?? '?'} bytes
            </div>
          ))}
        </div>
      )}

      <div className="flex gap-2 mt-2">
        <button onClick={load} disabled={loading} className="px-2 py-1 border border-edge rounded text-[10px] disabled:opacity-50">
          {loading ? 'Verifying…' : 'Verify Chain'}
        </button>
        <button onClick={exportJson} className="px-2 py-1 border border-edge rounded text-[10px]">Export Audit JSON</button>
      </div>

      <div className={`text-[10px] pt-2 border-t border-edge ${badgeClass}`}>
        {badge}
      </div>
      <div className="text-[10px] text-slate-400 mt-1">
        The hashes come from the server. Each entry commits to the one before it: SHA-256 over <span className="font-mono">prev|id|case|actor|role|ip|timestamp|action|details</span>. This page recomputes every digest and every link, so an edited or reordered entry is reported at its index.
      </div>
    </div>
  )
}
