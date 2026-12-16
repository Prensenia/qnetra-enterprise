'use client'
import { useEffect, useState } from 'react'
import { api, isBackendUnreachable } from '../../../lib/api'
import { Search } from 'lucide-react'
import { VASP_FALLBACK } from '../../../lib/vaspFallback'

/**
 * @typedef {{ name: string, platform?: string, fiu_registered?: boolean, fiu_status?: string | null, re_id?: string | null, lea_email?: string, freeze_sla?: string, kyc?: string, risk_tier?: string, notes?: string }} VaspEntry
 */

/** @type {Record<string, string>} */
const TIER_CLASS = {
  LOW: 'bg-emerald-900 text-emerald-300 border-emerald-700',
  MEDIUM: 'bg-amber-900 text-amber-300 border-amber-700',
  HIGH: 'bg-orange-900 text-orange-300 border-orange-700',
  CRITICAL: 'bg-red-900 text-red-300 border-red-700',
}

export default function VaspDirectoryPage() {
  const [data, setData] = useState(/** @type {{ vasps: VaspEntry[], banks: unknown[] }} */ ({ vasps: [], banks: [] }))
  const [source, setSource] = useState('loading')
  const [error, setError] = useState('')
  const [q, setQ] = useState('')

  useEffect(() => {
    let live = true
    api('/api/v1/vasp/directory')
      .then(d => {
        if (!live) return
        setData({ vasps: d?.vasps || [], banks: d?.banks || [] })
        setSource('server')
      })
      .catch(err => {
        if (!live) return
        // A bundled copy is a fallback, not the directory. Say so on screen.
        setData({ vasps: VASP_FALLBACK, banks: [] })
        setSource('bundled')
        setError(isBackendUnreachable(err) ? 'The server did not answer. Showing the bundled copy.' : String(err instanceof Error ? err.message : err).slice(0, 160))
      })
    return () => { live = false }
  }, [])

  const filtered = (data.vasps || []).filter(v => (v.name || '').toLowerCase().includes(q.toLowerCase()))

  return (
    <div className="p-6 space-y-4">
      <div>
        <h1 className="text-2xl font-bold text-cyan">VASP &amp; Exchange Intelligence Directory</h1>
        <div className="text-xs text-slate-400 mt-1">FIU-IND reporting status, nodal compliance desk, Sec 94 BNSS response SLA and risk tier for Indian cyber-fraud triage.</div>
      </div>
      {source === 'loading' && <div className="text-sm text-slate-400">Loading the directory…</div>}
      {source === 'bundled' && <div role="alert" className="text-sm text-amber-300 border border-amber-700 rounded p-2">{error}</div>}
      <input value={q} onChange={e => setQ(e.target.value)} aria-label="Search exchanges" placeholder="Search exchanges..." className="bg-panel border border-edge rounded px-3 py-2 w-64" />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {filtered.map(v => (
          <div key={v.name} className="min-w-0 bg-panel border border-edge rounded p-4 space-y-1">
            <div className="flex justify-between items-start gap-2">
              <div className="font-bold text-cyan min-w-0 break-words">{v.name}</div>
              <span className={`text-xs px-2 py-0.5 rounded border ${TIER_CLASS[v.risk_tier || ''] || TIER_CLASS.MEDIUM}`}>{v.risk_tier || 'MEDIUM'}</span>
            </div>
            <div className={`text-xs ${v.fiu_registered ? 'text-emerald-400' : 'text-red-400'}`}>
              {v.fiu_registered ? `FIU-IND Registered (${v.re_id})` : 'FIU-IND: Not Registered'}
            </div>
            {v.fiu_status && <div className="text-xs text-slate-400 break-words">{v.fiu_status}</div>}
            <div className="text-xs text-slate-400 break-words">Nodal compliance: {v.lea_email}</div>
            <div className="text-xs text-slate-400">Sec 94 BNSS freeze SLA: {v.freeze_sla}</div>
            <div className="text-xs text-slate-400">KYC: {v.kyc}</div>
            {v.notes && <div className="text-xs text-slate-400 pt-1 border-t border-edge">{v.notes}</div>}
          </div>
        ))}
      </div>
      {source !== 'loading' && filtered.length === 0 && (
        <div className="text-sm text-slate-400">
          {q ? `No exchange matches “${q}”.` : 'The directory returned no exchanges.'}
        </div>
      )}
    </div>
  )
}
