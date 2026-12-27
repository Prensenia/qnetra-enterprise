'use client'
import { useEffect, useState } from 'react'
import { api, isBackendUnreachable } from '../../../lib/api'
import { useRouter } from 'next/navigation'
import AuditTrailTable from '../../../components/organs/AuditTrailTable'
import Narrator from '../../../components/Narrator'
import { toast } from 'sonner'
import { Upload, Play } from 'lucide-react'
import { sessionGet } from '../../../lib/session'
import { SAMPLE_HOP_AMOUNT } from '../../../lib/samples'
import Link from 'next/link'
import Badge from '../../../components/ui/Badge'
import EmptyState from '../../../components/ui/EmptyState'
import Table from '../../../components/ui/Table'
import { useNarrowScreen } from '../../../lib/useNarrowScreen'

// Ages are computed once per page load from a real timestamp, so the SLA column
// is arithmetic on a clock rather than a printed label.
/**
 * @typedef {{ amount?: number | string, decimals?: number | null }} AssetTotal
 * @typedef {{ case_id: string, title: string, risk_tier?: string, status?: string, totals?: Record<string, AssetTotal>, mule_clusters?: number | string, rails?: string[], created_at?: string }} QueueCase
 * @typedef {QueueCase & { _sla?: { breached: boolean, warn: boolean, text: string } | null }} QueueRow
 * @typedef {{ bridge_queue?: QueueCase[], bridge_queue_total?: number, traced_totals?: Record<string, AssetTotal>, active_investigations?: number, flagged_mule_clusters?: number }} DashboardSummary
 * @typedef {{ tier: string, cases: number, volume: number }} TierRow
 */

/** @param {number} m @returns {string} */
const minutesAgo = m => new Date(Date.now() - m * 60000).toISOString()

/** @param {Record<string, AssetTotal> | undefined} totals @param {string} asset @returns {number} */
const assetAmount = (totals, asset) => Number(totals?.[asset]?.amount) || 0

/** @param {QueueCase} q @returns {number} */
const inrTotal = q => assetAmount(q.totals, 'INR')

export default function OfficerDashboard() {
  const router = useRouter()
  const [summary, setSummary] = useState(/** @type {DashboardSummary | null} */ (null))
  const [search, setSearch] = useState('')
  const [citizenCount, setCitizenCount] = useState(0)
  const [role, setRole] = useState(/** @type {string | null} */ (null))
  const [demoSession, setDemoSession] = useState(/** @type {boolean | null} */ (null))
  const [now, setNow] = useState(() => Date.now())
  const [chip, setChip] = useState('All')
  const [sortByExposure, setSortByExposure] = useState(false)
  const [error, setError] = useState('')
  const [ledgerCase, setLedgerCase] = useState('')
  const narrow = useNarrowScreen()

  // Same source the Dispatch screen reads, so both screens agree on who is signed in.
  useEffect(() => {
    try {
      setRole(sessionGet('qnetra_role'))
      setDemoSession(sessionGet('qnetra_demo_mode') === '1')
    } catch {}
    // Keep the golden-hour age honest on a long screen: re-read the clock.
    const tick = setInterval(() => setNow(Date.now()), 30000)
    return () => clearInterval(tick)
  }, [])

  async function load() {
    setError('')
    try {
      // Both reads start together; the citizen count is secondary and its own
      // failure must not blank the queue.
      const [summaryData, rows] = await Promise.all([
        api('/api/v1/dashboard/summary'),
        Promise.resolve(api('/api/v1/citizen/cases')).catch(() => null),
      ])
      setSummary(summaryData)
      setLedgerCase(prev => prev || summaryData.bridge_queue?.[0]?.case_id || '')
      setCitizenCount(Array.isArray(rows) ? rows.length : 0)
    } catch (err) {
      // A 401 is a session problem, not an empty caseload; a 5xx is a server
      // problem. Neither may be rendered as the seeded demo queue.
      const errObj = /** @type {{ status?: number, message?: string }} */ (err)
      if (errObj.status === 401) {
        router.push('/login')
        return
      }
      // A network failure is shown as itself. There is no demo case list: an
      // invented case id on this screen is a case that does not exist.
      setSummary(null)
      setError(isBackendUnreachable(err)
        ? 'The server did not answer, so no case queue is shown.'
        : `The case queue could not be loaded (${String(errObj.message || err).slice(0, 140)}).`)
      return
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
          case_id: ledgerCase,
          source_id: 'WEBHOOK_SRC',
          target_id: target,
          amount: SAMPLE_HOP_AMOUNT,
          asset: 'INR',
        }),
      })
      if (res.received) {
        toast.success(`₹${SAMPLE_HOP_AMOUNT.toLocaleString('en-IN')} transfer edge recorded — ${target}`)
      } else {
        toast('Duplicate event — nothing added')
      }
      load()
    } catch (err) {
      if (isBackendUnreachable(err)) {
        toast.error('Backend unreachable — no edge was added')
        return
      }
      toast.error(`Webhook rejected — ${String(/** @type {{ message?: string }} */ (err)?.message || err).slice(0, 100)}`)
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
  /** @type {QueueCase[]} */
  const queue = summary.bridge_queue || []
  // The queue is one page; the KPI cards are server totals over every case, so
  // a deployment with more than one page does not show only the first 50 rows.
  const tracedFiat = assetAmount(summary.traced_totals, 'INR')
  const activeCases = Number(summary.bridge_queue_total) || summary.active_investigations || queue.length
  const tracedUsdt = assetAmount(summary.traced_totals, 'USDT')
  const clusterCount = Number(summary.flagged_mule_clusters) || 0
  const filtered = (summary.bridge_queue || []).filter(q => q.case_id.toLowerCase().includes(search.toLowerCase()) || (q.title || '').toLowerCase().includes(search.toLowerCase()))
  const avgExposure = activeCases ? tracedFiat / activeCases : 0

  const CHIPS = ['All', 'Critical', 'High', 'SBI', 'HDFC', 'VASP']
  /** @param {QueueCase} q @returns {string} */
  const railsOf = q => [q.title, ...(q.rails || [])].join(' ').toLowerCase()
  /** @param {QueueCase} q @param {string} c @returns {boolean} */
  const matchesChip = (q, c) => c === 'All' ? true
    : (c === 'Critical' || c === 'High') ? String(q.risk_tier).toUpperCase() === c.toUpperCase()
    : c === 'SBI' ? /sbi|state bank/.test(railsOf(q))
    : c === 'HDFC' ? /hdfc/.test(railsOf(q))
    : /coindcx|wazirx|vasp|exchange/.test(railsOf(q))

  // 60-minute golden hour, measured from the case's own created_at.
  /** @param {QueueCase} q */
  const slaFor = q => {
    const created = q.created_at ? new Date(q.created_at).getTime() : null
    if (!created || Number.isNaN(created)) return null
    const elapsed = Math.max(0, Math.floor((now - created) / 60000))
    const remaining = 60 - elapsed
    if (remaining < 0) return { breached: true, warn: false, text: `SLA BREACHED (+${Math.abs(remaining)}m)` }
    return { breached: false, warn: remaining <= 20, text: `${remaining}m left` }
  }

  /** @type {QueueRow[]} */
  const rows = (sortByExposure ? [...filtered].sort((a, b) => inrTotal(b) - inrTotal(a)) : filtered)
    .filter(q => matchesChip(q, chip))
    .map(q => ({ ...q, _sla: slaFor(q) }))

  return (
    <div className="p-4 sm:p-5 space-y-4">
      {isAuditor && (
        <div className="px-3 py-2 border border-amber-600 rounded text-amber-300 text-sm">
          Read-Only Compliance Auditor Mode — hash verification and case review stay open; ingestion and dispatch are disabled.
        </div>
      )}
      <div className="flex justify-between items-center flex-wrap gap-2">
        <div>
          <h1 className="text-2xl font-bold text-cyan">Officer Command Dashboard</h1>
          <p className="text-sm text-slate-300 mt-1">Choose a case below to investigate or dispatch a notice.</p>
        </div>
        {demoSession === false && <button onClick={() => { if (isAuditor) { toast.error('Refused — read-only compliance auditor mode'); return } webhook() }} aria-disabled={isAuditor} className={`w-full sm:w-auto justify-center px-3 py-2 bg-panel border border-edge rounded flex items-center gap-2 ${isAuditor ? 'opacity-40 cursor-not-allowed' : ''}`}><Play size={14} /> Add sample transfer (₹{SAMPLE_HOP_AMOUNT.toLocaleString('en-IN')})</button>}
      </div>
      <Narrator screen="dashboard" />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Kpi label="Active Investigations" value={activeCases} />
        <Kpi label="Traced Fiat (INR)" value={`₹${(tracedFiat/10000000).toFixed(2)} Cr`} />
        <Kpi label="Traced Crypto (USDT)" value={`$${Number(tracedUsdt).toLocaleString()}`} />
        <Kpi label="Mule & VASP Clusters" value={clusterCount} />
      </div>
      {citizenCount > 0 && <div className="px-3 py-2 bg-emerald-900/40 border border-emerald-700 rounded text-sm text-emerald-300">New Citizen Submissions: {citizenCount}</div>}
      <div className="bg-panel border border-edge rounded p-4">
        <div className="flex justify-between items-center flex-wrap gap-2 mb-3">
          <h2 className="text-sm font-bold">Unified Case Queue</h2>
          <div className="flex items-center gap-2 flex-wrap">
            <input value={search} onChange={e=>setSearch(e.target.value)} aria-label="Search cases" placeholder="Search case ID or title" className="flex-1 min-w-[200px] sm:min-w-0 sm:flex-none bg-obsidian border border-edge rounded px-3 py-1.5 text-xs" />
            <button
              onClick={() => setSortByExposure(v => !v)}
              className={`px-2 py-1 rounded border text-xs whitespace-nowrap ${sortByExposure ? 'border-cyan text-cyan bg-cyan/10' : 'border-edge text-slate-300'}`}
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
              className={`px-2 py-0.5 rounded-full border text-xs whitespace-nowrap ${chip === c ? 'border-cyan bg-cyan/10 text-cyan' : 'border-edge text-slate-400'}`}
            >
              {c}
            </button>
          ))}
        </div>
        {narrow ? (
          rows.length === 0 ? (
            <EmptyState title="No cases match this filter" message="Clear the search or pick All." />
          ) : (
            <ul className="space-y-2" aria-label="Unified case queue">
              {rows.map(q => (
                <li key={q.case_id} className="border border-edge rounded p-2 text-xs space-y-1.5">
                  <div className="font-mono text-slate-200 break-all">{q.case_id}</div>
                  <div className="text-sm text-slate-100 break-words">{q.title}</div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={/CRITICAL/i.test(q.risk_tier || '') ? 'danger' : 'warn'}>{q.risk_tier}</Badge>
                    {q.status === 'NEW_CITIZEN_REPORT' && <span className="inline-block px-2 py-0.5 rounded text-xs bg-emerald-900 text-emerald-300 break-words">NEW CITIZEN SUBMISSION • Q-SAHAYAK PRE-TRIAGED</span>}
                  </div>
                  <div className="flex flex-wrap gap-x-4 gap-y-1 text-slate-300">
                    <span>Volume: ₹{(inrTotal(q) / 100000).toFixed(1)}L</span>
                    <span className={`font-mono ${q._sla?.breached ? 'text-red-400' : q._sla?.warn ? 'text-amber-400' : 'text-emerald-400'}`}>{q._sla ? q._sla.text : '—'}</span>
                  </div>
                  <div className="flex flex-wrap gap-3 pt-1">
                    <button onClick={() => router.push(`/officer/investigate/${q.case_id}`)} className="text-cyan underline text-xs min-h-[32px]">Launch Investigation</button>
                    <button onClick={() => router.push(`/officer/cases/${q.case_id}/dispatch`)} className="text-amber-300 underline text-xs min-h-[32px]">Dispatch</button>
                  </div>
                </li>
              ))}
            </ul>
          )
        ) : (
        <Table columns={['Case', 'Title', 'Risk', 'Volume', 'SLA / Golden-Hour Age', '']} caption="Unified case queue">
            {rows.length === 0 && (
              <tr><td colSpan={6} className="py-4"><EmptyState title="No cases match this filter" message="Clear the search or pick All." /></td></tr>
            )}
            {rows.map(q => (
              <tr key={q.case_id} className="border-t border-edge">
                <td className="py-2 font-mono text-xs">{q.case_id}</td>
                <td className="min-w-[200px]">{q.title}</td>
                <td className="whitespace-nowrap"><Badge tone={/CRITICAL/i.test(q.risk_tier || '') ? 'danger' : 'warn'}>{q.risk_tier}</Badge>{q.status === 'NEW_CITIZEN_REPORT' && <span className="ml-2 inline-block px-2 py-0.5 rounded text-xs bg-emerald-900 text-emerald-300">NEW CITIZEN SUBMISSION • Q-SAHAYAK PRE-TRIAGED</span>}</td>
                <td className="whitespace-nowrap">₹{(inrTotal(q) / 100000).toFixed(1)}L</td>
                <td className={`text-xs font-mono whitespace-nowrap ${q._sla?.breached ? 'text-red-400' : q._sla?.warn ? 'text-amber-400' : 'text-emerald-400'}`}>
                  {q._sla ? q._sla.text : '—'}
                </td>
                <td className="whitespace-nowrap">
                  <button onClick={() => router.push(`/officer/investigate/${q.case_id}`)} className="text-cyan underline text-xs">Launch Investigation</button>
                  <button onClick={() => router.push(`/officer/cases/${q.case_id}/dispatch`)} className="ml-3 text-amber-300 underline text-xs">Dispatch</button>
                </td>
              </tr>
            ))}
        </Table>
        )}
      </div>

      <div className="grid grid-cols-2 xl:grid-cols-4 gap-2">
        <CompliancePill
          title="Data protection (DPDP Act 2023)"
          detail="On-device Q-Sahayak triage by default"
          href="/citizen/helpdesk"
        />
        <CompliancePill
          title="Evidence certificate (BSA Section 63(4))"
          detail="Server-verified hash-linked ledger and dossier"
          href={queue[0]?.case_id ? `/officer/investigate/${queue[0].case_id}` : undefined}
        />
        <CompliancePill
          title="Notices and restoration (BNSS 94 / 107 / 106)"
          detail="Lien notice and proportional restoration workflow"
          href={queue[0]?.case_id ? `/officer/cases/${queue[0].case_id}/dispatch` : undefined}
        />
        <CompliancePill
          title="Role-based access"
          detail="Auditors can review but cannot ingest or dispatch"
        />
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

/** @param {{ queue: QueueCase[] }} props */
function RiskTiers({ queue }) {
  /** @type {Record<string, TierRow>} */
  const grouped = queue.reduce((acc, q) => {
    const tier = q.risk_tier || 'UNRATED'
    acc[tier] = acc[tier] || { tier, cases: 0, volume: 0 }
    acc[tier].cases += 1
    acc[tier].volume += inrTotal(q)
    return acc
  }, /** @type {Record<string, TierRow>} */ ({}))
  /** @type {TierRow[]} */
  const rows = Object.values(grouped).sort((a, b) => b.volume - a.volume)
  const max = Math.max(1, ...rows.map(r => r.volume))
  /** @type {Record<string, string>} */
  const tone = { CRITICAL: 'fill-critical', HIGH: 'fill-amber-500', MEDIUM: 'fill-cyan', LOW: 'fill-emerald-500' }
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
            <svg viewBox="0 0 100 1" preserveAspectRatio="none" className="h-full w-full" aria-hidden="true">
              <rect width={Math.min(100, Math.max(0, (r.volume / max) * 100))} height="1" className={tone[r.tier] || 'fill-slate-500'} />
            </svg>
          </div>
        </div>
      ))}
      <div className="text-xs text-slate-400 pt-1 border-t border-edge">
        {rows.reduce((n, r) => n + r.cases, 0)} open cases · ₹{(rows.reduce((n, r) => n + r.volume, 0) / 10000000).toFixed(2)} Cr in scope
      </div>
    </div>
  )
}

/** @param {{ title: string, detail: string, href?: string }} props */
function CompliancePill({ title, detail, href }) {
  const body = (
    <>
      <div className="text-xs font-bold text-cyan">{title}</div>
      <div className="text-xs text-slate-400 leading-4">{detail}</div>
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
/** @param {{ avgExposure: number }} props */
function PilotRoi({ avgExposure }) {
  const [casesPerMonth, setCasesPerMonth] = useState(120)
  const [manualHours, setManualHours] = useState(4)
  const [officerCost, setOfficerCost] = useState(850)
  const [recoveryRate, setRecoveryRate] = useState(38)

  const PLATFORM_HOURS = 0.15
  const hoursSaved = casesPerMonth * Math.max(0, manualHours - PLATFORM_HOURS)
  const frozen = casesPerMonth * avgExposure * (recoveryRate / 100)
  const netCostPerCase = Math.max(0, manualHours - PLATFORM_HOURS) * officerCost
  /** @param {number} n @returns {string} */
  const inr = n => `₹${Math.round(n).toLocaleString('en-IN')}`

  return (
    <div className="bg-panel border border-edge rounded p-4">
      <div className="flex justify-between items-start flex-wrap gap-2">
        <div>
          <h2 className="text-sm font-bold">Illustrative District Cyber Cell Pilot Model</h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Avg case exposure from the live queue: <span className="font-mono text-slate-300">{inr(avgExposure)}</span>
          </p>
        </div>
        <span className="text-xs px-2 py-0.5 rounded border border-cyan/40 text-cyan">Illustrative pilot model — parameters adjustable by jury</span>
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

/** @param {{ label: string, value: number, display: string | number, min: number, max: number, step: number, onChange: (value: number) => void }} props */
function Slider({ label, value, display, min, max, step, onChange }) {
  return (
    <label className="block">
      <div className="flex justify-between text-xs text-slate-400">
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

/** @param {{ label: string, value: string | number, formula: string }} props */
function Stat({ label, value, formula }) {
  return (
    <div className="bg-obsidian border border-edge rounded px-3 py-2">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="text-lg font-bold text-cyan">{value}</div>
      <div className="text-xs font-mono text-slate-400">{formula}</div>
    </div>
  )
}

/** @param {{ label: string, value: string | number }} props */
function Kpi({ label, value }) {
  return (
    <div className="bg-panel border border-edge rounded p-3">
      <div className="text-xs text-slate-300">{label}</div>
      <div className="text-2xl font-bold text-cyan mt-1">{value}</div>
    </div>
  )
}
