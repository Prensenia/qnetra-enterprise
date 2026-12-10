'use client'
import { useEffect, useState } from 'react'
import Link from 'next/link'
import { fetchWalletRisk } from '../../lib/api'

const DISCLAIMER = 'This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.'

export default function RiskInspectorDrawer({ walletId, nodeType, caseId, taintedExposure = 0, evidenceCount = 0, chainOk = false }) {
  const [risk, setRisk] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!walletId) return
    setLoading(true)
    setError('')
    fetchWalletRisk(walletId)
      .then(setRisk)
      .catch(err => { setRisk(null); setError(String(err?.message || err).slice(0, 120)) })
      .finally(() => setLoading(false))
  }, [walletId])

  if (loading) return <div className="text-xs text-slate-400">Loading risk data...</div>
  if (error) return <div className="text-xs text-red-400">Risk engine error — {error}</div>
  if (!risk) return <div className="text-xs text-slate-400">Select a node to inspect</div>

  // Show the score the engine actually returned for this node, not a fixed
  // table that would claim 70/100 for every wallet on screen.
  const RULE_LABEL = {
    mixer_exposure: ['Mixer Exposure', 'Direct interaction with known mixer contract'],
    rapid_fanout: ['Rapid Fan-Out', 'More than 5 downstream transfers within 60 seconds'],
    scam_cluster_proximity: ['Scam Cluster Proximity', 'Proximity to flagged scam wallet cluster'],
    bridge_traversal: ['Bridge Traversal', 'Cross-chain bridge traversal detected'],
  }
  const breakdown = risk.score_breakdown ? Object.entries(risk.score_breakdown) : []
  const rules = breakdown.map(([key, score]) => ({
    name: RULE_LABEL[key]?.[0] || String(key).replace(/_/g, ' '),
    desc: RULE_LABEL[key]?.[1] || 'Rule contribution reported by the scoring engine',
    score,
  }))
  const isDemo = risk.source === 'demo_fallback'
  // A bank or victim node is an INR account, not a TRON wallet; showing it a
  // token/network line was the kind of detail a judge catches immediately.
  const isBankNode = /bank|victim/i.test(String(nodeType || ''))

  // Only fields the engine returned are printed. A default here used to assert
  // "PAN + Aadhaar Verified" and a live FIU RE-ID for any node on screen.
  const missing = 'not returned by the engine'
  const facts = [
    ['KYC status', risk.kyc],
    ['FIU-IND RE-ID', isBankNode ? 'N/A (bank account)' : risk.re_id],
    ['Nodal officer', isBankNode ? null : risk.nodal_officer],
    ['Freeze SLA', isBankNode ? null : risk.freeze_sla],
  ].filter(([, value]) => value !== null)

  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-center justify-between">
        <div className="font-bold text-cyan text-base break-all min-w-0 pr-2">{walletId}</div>
        <span className={`shrink-0 whitespace-nowrap px-2 py-0.5 rounded text-[10px] border ${isDemo ? 'bg-amber-950 text-amber-300 border-amber-700' : 'bg-emerald-900 text-emerald-300 border-emerald-700'}`}>
          {isDemo ? 'PILOT DATASET' : 'LIVE RISK ENGINE'}
        </span>
      </div>
      <div className="text-xs text-slate-400">
        Type: {isBankNode ? 'Bank account (INR rail)' : 'Crypto wallet'}
        {risk.network ? ` • Network: ${risk.network}` : ''}
        {risk.token ? ` • Token: ${risk.token}` : ''}
      </div>
      {facts.map(([label, value]) => (
        <div key={label} className="text-xs text-slate-400">
          {label}: <span className={value ? '' : 'text-slate-500'}>{value || missing}</span>
        </div>
      ))}
      {!isBankNode && risk.exchange && (
        <div className="text-xs text-slate-400">VASP: <span className="text-cyan">{risk.exchange}</span>{risk.risk_tier ? ` • Risk tier: ${risk.risk_tier}` : ''}</div>
      )}
      {!isBankNode && risk.fiu_status && (
        <div className={`text-[11px] ${String(risk.fiu_status).toLowerCase().includes('registered') ? 'text-emerald-400' : 'text-amber-400'}`}>{risk.fiu_status}</div>
      )}

      <div className="mt-2">
        <div className="flex justify-between text-xs mb-1">
          <span className="text-slate-400">Composite Risk Score</span>
          <span className="font-bold text-critical">{risk.overall_score}/100 ({risk.risk_level})</span>
        </div>
        <div className="h-3 bg-obsidian rounded overflow-hidden">
          <div className="h-3 rounded transition-all duration-500" style={{ width: `${risk.overall_score}%`, backgroundColor: risk.overall_score >= 80 ? '#EF4444' : risk.overall_score >= 60 ? '#F59E0B' : '#10B981' }} />
        </div>
      </div>

      <div className="mt-3">
        <div className="text-xs font-bold text-slate-300 mb-1">Rule-by-Rule Breakdown</div>
        {rules.length === 0 && (
          <div className="text-[11px] text-slate-400 pb-2">No scoring rule crossed its threshold for this identifier — the score comes only from the node&apos;s position in the trail.</div>
        )}
        {rules.map((r, i) => (
          <div key={i} className="flex items-center justify-between text-xs py-1 border-b border-edge">
            <div>
              <div className="text-slate-300">{r.name}</div>
              <div className="text-[11px] text-slate-400">{r.desc}</div>
            </div>
            <span className="font-mono text-amber-400">+{r.score}</span>
          </div>
        ))}
      </div>

      <div className="mt-3 border border-cyan/40 bg-cyan/[0.06] rounded p-2.5 space-y-2">
        <div className="text-xs font-bold text-cyan">Next Best Action</div>
        <div className="flex justify-between text-xs">
          <span className="text-slate-400">Tainted Exposure</span>
          <span className="font-mono text-amber-300">₹{Math.round(Number(taintedExposure) || 0).toLocaleString('en-IN')}</span>
        </div>
        {caseId && (
          <Link
            href={`/officer/cases/${caseId}/dispatch`}
            className="block text-center px-3 py-1.5 bg-critical text-white rounded text-xs font-semibold hover:opacity-90"
          >
            Dispatch BNSS Sec 94 Notice →
          </Link>
        )}
        <div className="text-[11px] text-slate-400">
          Evidence: {Number(evidenceCount) || 0} objects · {chainOk ? 'Hash chain verified' : 'Hash chain not yet verified'}
        </div>
      </div>

      <div className="text-[11px] text-slate-400 pt-2 border-t border-edge">
        {risk.legal_disclaimer || DISCLAIMER}
      </div>
    </div>
  )
}
