'use client'
import { useEffect, useState } from 'react'
import Link from 'next/link'
import { fetchWalletRisk } from '../../lib/api'
import ErrorBanner from '../ErrorBanner'

const DISCLAIMER = 'This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.'

// Format a taint total the server reported. A missing value is printed as
// unknown instead of a zero that a reader would take as a measurement.
/** @param {unknown} value @returns {string} */
function formatTotal(value) {
  return Number.isFinite(Number(value)) ? Number(value).toLocaleString('en-IN') : 'not reported by the server'
}

/**
 * @typedef {{ type?: string, verification_status?: string, evidence_id?: string, source_locator?: string, confidence?: number | string }} RiskNode
 * @typedef {{ rule?: string, description?: string, points?: number | string }} RulePoint
 * @typedef {{ score?: number, risk_level?: string, score_breakdown?: Record<string, unknown>, rule_points?: RulePoint[], totals?: Record<string, number | string | null>, score_basis?: string, hop_limit?: number, legal_disclaimer?: string }} RiskData
 */

/** @param {{ walletId?: string | null, node?: RiskNode | null, caseId?: string, evidenceCount?: number, chainOk?: boolean }} props */
export default function RiskInspectorDrawer({ walletId, node = null, caseId, evidenceCount = 0, chainOk = false }) {
  const [risk, setRisk] = useState(/** @type {RiskData | null} */ (null))
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  function load() {
    if (!walletId) return
    setLoading(true)
    setError('')
    fetchWalletRisk(walletId)
      .then(setRisk)
      .catch(err => { setRisk(null); setError(String(err instanceof Error ? err.message : err).slice(0, 160)) })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    setRisk(null)
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [walletId])

  if (!walletId) return <div className="text-xs text-slate-400">Select a node to inspect</div>
  if (loading) return <div className="text-xs text-slate-400">Loading risk data...</div>
  if (error) return <ErrorBanner title="Risk data could not be loaded" message={error} onRetry={load} retrying={loading} />

  const score = risk?.score
  const scored = typeof score === 'number'
  const breakdown = risk?.score_breakdown ? Object.entries(risk.score_breakdown) : []
  const rulePoints = risk && Array.isArray(risk.rule_points) ? risk.rule_points : []
  const totals = risk?.totals || {}
  const isBankNode = /bank|victim/i.test(String(node?.type || ''))
  const missing = 'not returned by the engine'

  return (
    <div className="space-y-3 text-sm">
      <div className="font-bold text-cyan text-base break-all">{walletId}</div>

      <div className="text-xs text-slate-400 space-y-0.5">
        <div>Type: {node?.type || 'not reported by the server'}</div>
        <div>Verification: <span className={node?.verification_status === 'confirmed' ? 'text-emerald-300' : 'text-amber-300'}>{node?.verification_status || 'alleged'}</span></div>
        <div>Exhibit: <span className="font-mono break-all">{node?.evidence_id || 'no stored exhibit'}</span></div>
        <div>Source locator: <span className="font-mono">{node?.source_locator || 'not reported'}</span></div>
        <div>Confidence: {node?.confidence ?? 'not reported'}</div>
      </div>

      <div className="mt-2">
        <div className="flex justify-between text-xs mb-1">
          <span className="text-slate-400">Composite risk</span>
          {scored
            ? <span className="font-bold text-critical">{score}/100 ({risk?.risk_level})</span>
            : <span className="font-bold text-amber-300 text-right">{score || 'UNSCORED — NO LIVE ON-CHAIN FEED'}</span>}
        </div>
        {scored && (
          <div className="h-3 bg-obsidian rounded overflow-hidden">
            <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="h-full w-full" aria-hidden="true">
              <rect width={Math.max(0, Math.min(100, Number(score)))} height="1" className={score >= 60 ? 'fill-critical' : 'fill-healthy'} />
            </svg>
          </div>
        )}
        {risk?.score_basis && <div className="text-xs text-slate-400 mt-1">Basis: {risk.score_basis}</div>}
      </div>

      <div className="text-xs text-slate-400">
        <div>Server taint totals</div>
        <div>INR: {formatTotal(totals.INR)}</div>
        <div>USDT: {formatTotal(totals.USDT)}</div>
        {risk?.hop_limit && <div>Trace depth limit (edges): {risk.hop_limit}</div>}
      </div>

      <div className="mt-3">
        <div className="text-xs font-bold text-slate-300 mb-1">Rule-by-Rule Breakdown</div>
        {rulePoints.length === 0 && breakdown.length === 0 && (
          <div className="text-xs text-slate-400 pb-2">No scoring rule was returned for this identifier.</div>
        )}
        {rulePoints.map((item, index) => (
          <div key={`${item.rule}-${index}`} className="flex items-start justify-between gap-2 text-xs py-1 border-b border-edge">
            <span className="text-slate-300">
              {item.rule}
              {item.description && <span className="block text-slate-500">{item.description}</span>}
            </span>
            <span className="font-mono text-amber-400 shrink-0">+{Number(item.points) || 0} pts</span>
          </div>
        ))}
        {rulePoints.length === 0 && breakdown.map(([key, value]) => (
          <div key={key} className="flex items-center justify-between text-xs py-1 border-b border-edge">
            <span className="text-slate-300 capitalize">{String(key).replace(/_/g, ' ')}</span>
            <span className="font-mono text-amber-400">
              {typeof value === 'number' ? `+${value}` : typeof value === 'boolean' ? (value ? 'flag only, no points' : 'not present') : String(value)}
            </span>
          </div>
        ))}
      </div>

      <div className="mt-3 border border-cyan/40 bg-cyan/[0.06] rounded p-2.5 space-y-2">
        <div className="text-xs font-bold text-cyan">Next Best Action</div>
        {caseId && (
          <Link
            href={`/officer/cases/${caseId}/dispatch`}
            className="block text-center px-3 py-1.5 bg-critical text-white rounded text-xs font-semibold hover:opacity-90"
          >
            Draft Legal Notice (Preview Only)
          </Link>
        )}
        <div className="text-xs text-slate-400">
          Evidence: {Number(evidenceCount) || 0} objects · {chainOk ? 'Server chain links match' : 'Server chain not verified'}
        </div>
      </div>

      <div className="text-xs text-slate-400 pt-2 border-t border-edge">
        {risk?.legal_disclaimer || DISCLAIMER}
      </div>
    </div>
  )
}
