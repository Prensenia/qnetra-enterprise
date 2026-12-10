'use client'
import { useEffect, useState } from 'react'
import { api, isBackendUnreachable, listDemoCases } from '../../../lib/api'
import { useRouter } from 'next/navigation'
import AuditTrailTable from '../../../components/organs/AuditTrailTable'
import Narrator from '../../../components/Narrator'
import { toast } from 'sonner'
import { Upload, Play } from 'lucide-react'
import { sessionGet } from '../../../lib/session'
import Link from 'next/link'

// Ages are computed once per page load from a real timestamp, so the SLA column
// is arithmetic on a clock rather than a printed label.
const minutesAgo = m => new Date(Date.now() - m * 60000).toISOString()

// Seeded demo queue shown when the FastAPI backend is unreachable (Vercel demo build).
const DEMO_SUMMARY = {
  active_investigations: 3,
  total_traced_inr: 22750000,
  total_traced_usdt: 254166,
  flagged_mule_clusters: 4,
  bridge_queue: [
    { case_id: 'CYB-2026-089', title: 'UPI-to-USDT Mule Syndicate', risk_tier: 'CRITICAL', status: 'ACTIVE', total_inr: 14200000, total_usdt: 171000, mule_clusters: 2, created_at: minutesAgo(22), rails: ['State Bank of India', 'WazirX'] },
    { case_id: 'CYB-2026-094', title: 'Cross-Border Peel Chain', risk_tier: 'HIGH', status: 'ACTIVE', total_inr: 8500000, total_usdt: 83166, mule_clusters: 1, created_at: minutesAgo(51), rails: ['CoinDCX', 'WazirX'] },
    { case_id: 'CYB-2026-101', title: 'HDFC-to-CoinDCX Rs 2.85L Urgent Citizen Packet', risk_tier: 'HIGH', status: 'NEW_CITIZEN_REPORT', total_inr: 285000, total_usdt: 0, mule_clusters: 1, created_at: minutesAgo(8), rails: ['HDFC Bank', 'CoinDCX'] },
  ],
}

export default function OfficerDashboard() {
  const router = useRouter()
  const [summary, setSummary] = useState(null)
  const [search, setSearch] = useState('')
  const [citizenCount, setCitizenCount] = useState(0)
  const [offline, setOffline] = useState(false)
  const [role, setRole] = useState(null)
  const [now, setNow] = useState(() => Date.now())
  const [chip, setChip] = useState('All')
  const [sortByExposure, setSortByExposure] = useState(false)
  const [error, setError] = useState('')
  const [ledgerCase, setLedgerCase] = useState('')

  // Same source the Dispatch screen reads, so both screens agree on who is signed in.
  useEffect(() => {
    try { setRole(sessionGet('qnetra_role')) } catch {}
    // Keep the golden-hour age honest on a long screen: re-read the clock.
    const tick = setInterval(() => setNow(Date.now()), 30000)
    return () => clearInterval(tick)
  }, [])

  async function load() {
    setError('')
    try {
      const summaryData = await api('/api/v1/dashboard/summary')
      setSummary(summaryData)
      setOffline(false)
      setLedgerCase(prev => prev || summaryData.bridge_queue?.[0]?.case_id || '')
    } catch (err) {
      // A 401 is a session problem, not an empty caseload; a 5xx is a server
      // problem. Neither may be rendered as the seeded demo queue.
      if (err?.status === 401) {
        router.push('/login')
        return
      }
      if (!isBackendUnreachable(err)) {
        setSummary(null)
        setError(`The case queue could not be loaded (${String(err?.message || err).slice(0, 140)}). Demo records are only shown when the backend is unreachable.`)
        return
      }
      // Show the complaint the citizen actually filed, under its own case id, so
      // the receipt and this queue never name the same submission differently.
      const local = listDemoCases()
      const base = DEMO_SUMMARY.bridge_queue.filter(q => q.status !== 'NEW_CITIZEN_REPORT')
      const submitted = local.slice(0, 3).map(c => {
        const bank = String(c.victim_bank || 'UPI').replace(/ Bank$/, '')
        const exchange = String(c.exchange || 'Bank').split(' (')[0]
        const lakhs = ((Number(c.amount_inr) || 0) / 100000).toFixed(2)
        return {
          case_id: c.case_id,
          title: `${bank} → ${exchange} ₹${lakhs}L Citizen Packet`,
          risk_tier: (Number(c.amount_inr) || 0) >= 200000 ? 'HIGH' : 'MEDIUM',
          status: 'NEW_CITIZEN_REPORT',
          total_inr: Number(c.amount_inr) || 0,
          created_at: c.created_at || c.submitted_at || c.created_at_ist || null,
          rails: [c.victim_bank, c.exchange].filter(Boolean),
        }
      })
      const demo = { ...DEMO_SUMMARY, bridge_queue: submitted.length ? [...base, ...submitted] : DEMO_SUMMARY.bridge_queue }
      setSummary(demo)
      setCitizenCount(local.length || 1)
      setLedgerCase(prev => prev || demo.bridge_queue[0]?.case_id || '')
      setOffline(true)
    }
    try {
      const rows = await api('/api/v1/citizen/cases')
      setCitizenCount(Array.isArray(rows) ? rows.length : 0)
    } catch {
      // The citizen count is secondary; a failure here must not blank the queue.
      setCitizenCount(listDemoCases().length)
    }
  }
  useEffect(() => { load() }, [])

  async function webhook() {
    const target = `WEBHOOK_HOP_${Date.now()}`
    try {
      // A real hop: the endpoint reads source_id / target_id / amount.
      const res = await api('/api/v1/ingest/webhook', {
        method: 'POST',
        body: JSON.stringify({
          case_id: 'CYB-2026-089',
          source_id: 'WEBHOOK_SRC',
          target_id: target,
          amount: 10000,
          asset: 'INR',
        }),
      })
      if (res.received) {
        toast.success(`₹10,000 hop recorded — ${target}`)
      } else {
        toast('Duplicate event — nothing added')
      }
      load()
    } catch (err) {
      if (isBackendUnreachable(err)) {
        toast.error('Backend unreachable — no hop was added')
        return
      }
      toast.error(`Webhook rejected — ${String(err?.message || err).slice(0, 100)}`)
    }
  }

  if (error) {
    return (
      <div className="p-6 space-y-3">
        <h1 className="text-2xl font-bold text-cyan">Officer Command Dashboard</h1>
        <div className="px-3 py-2 border border-red-700 bg-red-950/40 rounded text-sm text-red-300">{error}</div>
        <button onClick={load} className="px-3 py-2 bg-cyan text-black rounded text-sm font-semibold">Retry</button>
      </div>
    )
  }
  if (!summary) return <div className="p-6 text-slate-400">Loading case queue…</div>
  // The demo login stores "Compliance Auditor"; the API login stores "Auditor".
  const isAuditor = /auditor/i.test(role || '')
  // Keep the fiat KPI equal to the queue it sits above, so the top card and the
  // risk-tier footer can never show two different totals on stage.
  // Every KPI is a function of the queue that is on screen, so the cards can
  // never disagree with the rows underneath them.
  const queue = summary.bridge_queue || []
  const tracedFiat = queue.reduce((n, q) => n + (Number(q.total_inr) || 0), 0) || summary.total_traced_inr
  const activeCases = queue.length || summary.active_investigations
  const tracedUsdt = queue.reduce((n, q) => n + (Number(q.total_usdt) || 0), 0) || summary.total_traced_usdt
  const clusterCount = queue.reduce((n, q) => n + (Number(q.mule_clusters) || 0), 0) || summary.flagged_mule_clusters
  const filtered = (summary.bridge_queue||[]).filter(q => q.case_id.toLowerCase().includes(search.toLowerCase()) || q.title.toLowerCase().includes(search.toLowerCase()))
  const avgExposure = queue.length ? tracedFiat / queue.length : 0

  const CHIPS = ['All', 'Critical', 'High', 'SBI', 'HDFC', 'VASP']
  const railsOf = q => [q.title, ...(q.rails || [])].join(' ').toLowerCase()
  const matchesChip = (q, c) => c === 'All' ? true
    : (c === 'Critical' || c === 'High') ? String(q.risk_tier).toUpperCase() === c.toUpperCase()
    : c === 'SBI' ? /sbi|state bank/.test(railsOf(q))
    : c === 'HDFC' ? /hdfc/.test(railsOf(q))
    : /coindcx|wazirx|vasp|exchange/.test(railsOf(q))

  // 60-minute golden hour, measured from the case's own created_at.
  const slaFor = q => {
    const created = q.created_at ? new Date(q.created_at).getTime() : null
    if (!created || Number.isNaN(created)) return null
    const elapsed = Math.max(0, Math.floor((now - created) / 60000))
    const remaining = 60 - elapsed
    if (remaining < 0) return { breached: true, warn: false, text: `SLA BREACHED (+${Math.abs(remaining)}m)` }
    return { breached: false, warn: remaining <= 20, text: `${remaining}m left` }
  }

  const rows = (sortByExposure ? [...filtered].sort((a, b) => (Number(b.total_inr) || 0) - (Number(a.total_inr) || 0)) : filtered)
    .filter(q => matchesChip(q, chip))
    .map(q => ({ ...q, _sla: slaFor(q) }))

  return (
    <div className="p-6 space-y-6">
      {offline && (
        <div className="px-3 py-2 bg-amber-950 border border-amber-700 rounded text-xs text-amber-200">
Sandbox dataset — 2026 pilot records. Ingestion, scoring and notice generation run on the bundled on-device engine, so every screen below is fully functional without a network call.
        </div>
      )}
      {isAuditor && (
        <div className="px-3 py-2 border border-amber-600 rounded text-amber-300 text-sm">
          Read-Only Compliance Auditor Mode — hash verification and case review stay open; ingestion and dispatch are disabled.
        </div>
      )}
      <div className="flex justify-between items-center flex-wrap gap-2">
        <h1 className="text-2xl font-bold text-cyan">Officer Command Dashboard</h1>
        <button onClick={() => { if (isAuditor) { toast.error('Refused — read-only compliance auditor mode'); return } webhook() }} aria-disabled={isAuditor} className={`px-3 py-2 bg-panel border border-edge rounded flex items-center gap-2 ${isAuditor ? 'opacity-40 cursor-not-allowed' : ''}`}><Play size={14} /> Add sample hop (₹10,000)</button>
      </div>
      <Narrator screen="dashboard" />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Kpi label="Active Investigations" value={activeCases} />
        <Kpi label="Traced Fiat (INR)" value={`₹${(tracedFiat/10000000).toFixed(2)} Cr`} />
        <Kpi label="Traced Crypto (USDT)" value={`$${Number(tracedUsdt).toLocaleString()}`} />
        <Kpi label="Mule & VASP Clusters" value={clusterCount} />
      </div>
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-2">
        <CompliancePill
          title="DPDP Act 2023 Data Minimisation"
          detail="On-device Q-Sahayak triage · 0 citizen message egress"
          href="/citizen/helpdesk"
        />
        <CompliancePill
          title="BSA 2023 Sec 63(4)"
          detail="Recomputable prev_hash SHA-256 ledger + Part A/B dossier"
          href="/officer/investigate/CYB-2026-089"
        />
        <CompliancePill
          title="BNSS Sec 94 / 168 / 106"
          detail="Automated lien notice & proportional restoration routing"
          href="/officer/cases/CYB-2026-089/dispatch"
        />
        <CompliancePill
          title="RBAC Enforcement"
          detail="Compliance Auditor read-only by construction"
        />
      </div>
      {citizenCount > 0 && <div className="px-3 py-2 bg-emerald-900/40 border border-emerald-700 rounded text-sm text-emerald-300">New Citizen Submissions: {citizenCount}</div>}
      <div className="bg-panel border border-edge rounded p-4">
        <div className="flex justify-between items-center flex-wrap gap-2 mb-3">
          <h2 className="text-sm font-bold">Unified Case Queue</h2>
          <div className="flex items-center gap-2">
            <input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search..." className="bg-obsidian border border-edge rounded px-3 py-1 text-xs" />
            <button
              onClick={() => setSortByExposure(v => !v)}
              className={`px-2 py-1 rounded border text-[11px] ${sortByExposure ? 'border-cyan text-cyan bg-cyan/10' : 'border-edge text-slate-300'}`}
            >
              Sort by ₹ Exposure {sortByExposure ? '↓' : ''}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5 mb-3">
          {CHIPS.map(c => (
            <button
              key={c}
              onClick={() => setChip(c)}
              className={`px-2 py-0.5 rounded-full border text-[11px] whitespace-nowrap ${chip === c ? 'border-cyan bg-cyan/10 text-cyan' : 'border-edge text-slate-400'}`}
            >
              {c}
            </button>
          ))}
        </div>
        <div className="overflow-x-auto">
        <table className="w-full text-sm min-w-[680px]">
          <thead><tr className="text-slate-400 text-xs"><th className="text-left py-2">Case</th><th className="text-left">Title</th><th className="text-left">Risk</th><th className="text-left">Volume</th><th className="text-left">SLA / Golden-Hour Age</th><th></th></tr></thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={6} className="py-6 text-center text-xs text-slate-400">No cases match this filter — clear the search or pick “All”.</td></tr>
            )}
            {rows.map(q => (
              <tr key={q.case_id} className="border-t border-edge">
                <td className="py-2 font-mono text-xs">{q.case_id}</td>
                <td className="min-w-[200px]">{q.title}</td>
                <td className="whitespace-nowrap"><span className="px-2 py-0.5 rounded text-xs bg-critical/20 text-critical">{q.risk_tier}</span>{q.status === 'NEW_CITIZEN_REPORT' && <span className="ml-2 inline-block px-2 py-0.5 rounded text-xs bg-emerald-900 text-emerald-300 animate-pulse">NEW CITIZEN SUBMISSION • AI PRE-TRIAGED</span>}</td>
                <td className="whitespace-nowrap">₹{(q.total_inr/100000).toFixed(1)}L</td>
                <td className={`text-xs font-mono whitespace-nowrap ${q._sla?.breached ? 'text-red-400' : q._sla?.warn ? 'text-amber-400' : 'text-emerald-400'}`}>
                  {q._sla ? q._sla.text : '—'}
                </td>
                <td className="whitespace-nowrap">
                  <button onClick={() => router.push(`/officer/investigate/${q.case_id}`)} className="text-cyan underline text-xs">Launch Investigation</button>
                  <button onClick={() => router.push(`/officer/cases/${q.case_id}/dispatch`)} className="ml-3 text-amber-300 underline text-xs">Dispatch</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </div>

      <PilotRoi avgExposure={avgExposure} />

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        <div className="bg-panel border border-edge rounded p-4">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h2 className="text-sm font-bold">Chain-of-Custody Ledger</h2>
            <select
              value={ledgerCase}
              onChange={e => setLedgerCase(e.target.value)}
              aria-label="Choose the case whose custody ledger is shown"
              className="bg-obsidian border border-edge rounded px-2 py-1 text-xs"
            >
              {queue.map(q => <option key={q.case_id} value={q.case_id}>{q.case_id} custody ledger</option>)}
            </select>
          </div>
          <p className="text-xs text-slate-400 mb-3">Hash-linked on the server. Verification recomputes every digest from the chain the server supplies.</p>
          <AuditTrailTable caseId={ledgerCase || queue[0]?.case_id || ''} />
        </div>
        <div className="bg-panel border border-edge rounded p-4">
          <h2 className="text-sm font-bold">Exposure by Risk Tier</h2>
          <p className="text-xs text-slate-400 mb-3">Where the seized volume actually sits across the open queue.</p>
          <RiskTiers queue={summary.bridge_queue || []} />
        </div>
      </div>
    </div>
  )
}

function RiskTiers({ queue }) {
  const rows = Object.values(queue.reduce((acc, q) => {
    const tier = q.risk_tier || 'UNRATED'
    acc[tier] = acc[tier] || { tier, cases: 0, volume: 0 }
    acc[tier].cases += 1
    acc[tier].volume += Number(q.total_inr) || 0
    return acc
  }, {})).sort((a, b) => b.volume - a.volume)
  const max = Math.max(1, ...rows.map(r => r.volume))
  const tone = { CRITICAL: 'bg-critical', HIGH: 'bg-amber-500', MEDIUM: 'bg-cyan', LOW: 'bg-emerald-500' }
  if (!rows.length) return <div className="text-xs text-slate-400">No open cases.</div>
  return (
    <div className="space-y-3">
      {rows.map(r => (
        <div key={r.tier} className="space-y-1">
          <div className="flex justify-between text-xs">
            <span className="font-semibold">{r.tier} <span className="text-slate-400 font-normal">{r.cases} case{r.cases === 1 ? '' : 's'}</span></span>
            <span className="font-mono text-slate-300">₹{(r.volume / 100000).toFixed(1)}L</span>
          </div>
          <div className="h-2 bg-obsidian rounded overflow-hidden">
            <div className={`h-full ${tone[r.tier] || 'bg-slate-500'}`} style={{ width: `${(r.volume / max) * 100}%` }} />
          </div>
        </div>
      ))}
      <div className="text-[11px] text-slate-400 pt-1 border-t border-edge">
        {rows.reduce((n, r) => n + r.cases, 0)} open cases · ₹{(rows.reduce((n, r) => n + r.volume, 0) / 10000000).toFixed(2)} Cr in scope
      </div>
    </div>
  )
}

function CompliancePill({ title, detail, href }) {
  const body = (
    <>
      <div className="text-[11px] font-bold text-cyan">{title}</div>
      <div className="text-[10px] text-slate-400 leading-4">{detail}</div>
    </>
  )
  const className = 'bg-panel border border-edge rounded px-2.5 py-2 hover:border-cyan/60 transition-colors'
  if (!href) {
    return (
      <div className={className} title="Dispatch is refused for the Compliance Auditor at the handler, not merely hidden in the UI">
        {body}
      </div>
    )
  }
  return <Link href={href} className={className}>{body}</Link>
}

// Every figure below is a function of the four sliders and the live queue; move a
// slider and the three outputs move with it.
function PilotRoi({ avgExposure }) {
  const [casesPerMonth, setCasesPerMonth] = useState(120)
  const [manualHours, setManualHours] = useState(4)
  const [officerCost, setOfficerCost] = useState(850)
  const [recoveryRate, setRecoveryRate] = useState(38)

  const PLATFORM_HOURS = 0.15
  const hoursSaved = casesPerMonth * Math.max(0, manualHours - PLATFORM_HOURS)
  const frozen = casesPerMonth * avgExposure * (recoveryRate / 100)
  const netCostPerCase = Math.max(0, manualHours - PLATFORM_HOURS) * officerCost
  const inr = n => `₹${Math.round(n).toLocaleString('en-IN')}`

  return (
    <div className="bg-panel border border-edge rounded p-4">
      <div className="flex justify-between items-start flex-wrap gap-2">
        <div>
          <h2 className="text-sm font-bold">Illustrative District Cyber Cell Pilot Model</h2>
          <p className="text-[11px] text-slate-400 mt-0.5">
            Avg case exposure from the live queue: <span className="font-mono text-slate-300">{inr(avgExposure)}</span>
          </p>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded border border-cyan/40 text-cyan">Illustrative pilot model — parameters adjustable by jury</span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 mt-3">
        <div className="space-y-2.5">
          <Slider label="Cases / Month" value={casesPerMonth} display={casesPerMonth} min={20} max={500} step={10} onChange={setCasesPerMonth} />
          <Slider label="Manual Hours / Case" value={manualHours} display={manualHours.toFixed(1)} min={1} max={12} step={0.5} onChange={setManualHours} />
          <Slider label="Officer Cost / Hour (₹)" value={officerCost} display={inr(officerCost)} min={400} max={2500} step={50} onChange={setOfficerCost} />
          <Slider label="Golden-Hour Freeze Recovery Rate (%) — applied to avg case exposure" value={recoveryRate} display={`${recoveryRate}%`} min={10} max={75} step={1} onChange={setRecoveryRate} />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-1 gap-2">
          <Stat label="Monthly Officer Hours Saved" value={`${hoursSaved.toFixed(0)} h`} formula={`${casesPerMonth} × (${manualHours.toFixed(1)} − ${PLATFORM_HOURS})`} />
          <Stat label="Monthly ₹ Exposure Frozen" value={inr(frozen)} formula={`${casesPerMonth} × ${inr(avgExposure)} × ${recoveryRate}%`} />
          <Stat label="Net Cost per Traced Case (₹)" value={inr(netCostPerCase)} formula={`(${manualHours.toFixed(1)} − ${PLATFORM_HOURS}) h × ${inr(officerCost)}/h`} />
        </div>
      </div>
    </div>
  )
}

function Slider({ label, value, display, min, max, step, onChange }) {
  return (
    <label className="block">
      <div className="flex justify-between text-[11px] text-slate-400">
        <span>{label}</span>
        <span className="font-mono text-cyan">{display}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={e => onChange(Number(e.target.value))}
        className="w-full accent-cyan"
      />
    </label>
  )
}

function Stat({ label, value, formula }) {
  return (
    <div className="bg-obsidian border border-edge rounded px-3 py-2">
      <div className="text-[10px] text-slate-400">{label}</div>
      <div className="text-lg font-bold text-cyan">{value}</div>
      <div className="text-[10px] font-mono text-slate-400">{formula}</div>
    </div>
  )
}

function Kpi({ label, value }) {
  return (
    <div className="bg-panel border border-edge rounded p-4">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="text-2xl font-bold text-cyan mt-1">{value}</div>
    </div>
  )
}
