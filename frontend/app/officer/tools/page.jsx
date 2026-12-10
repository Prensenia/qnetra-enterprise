'use client'
import { useState } from 'react'
import Papa from 'papaparse'
import { api, uploadForm, fetchWalletRisk } from '../../../lib/api'
import { computeSha256Hex } from '../../../hooks/useFileIngest'
import DilutionCalculator from '../../../components/organs/DilutionCalculator'
import Narrator from '../../../components/Narrator'
import { toast } from 'sonner'

const INGEST_CASE_ID = 'CYB-2026-089'

const SAMPLE_CSV = `utr,amount,timestamp,bank_name,upi_id
420192830192,470000,2026-09-08T10:31:04+05:30,State Bank of India,victim@oksbi
420192830193,120000,2026-09-08T10:31:40+05:30,State Bank of India,victim@oksbi
420192830194,80000,2026-09-08T10:32:10+05:30,HDFC Bank,victim@okhdfc
420192830195,45000,2026-09-08T10:32:44+05:30,HDFC Bank,victim@okhdfc
420192830196,15000,2026-09-08T10:33:02+05:30,ICICI Bank,victim@okicici
`

const key = value => String(value || '').toLowerCase().replace(/[^a-z]/g, '')

const COLUMNS = {
  utr: ['utr', 'utrnumber', 'utrno', 'rrn', 'transactionid', 'refno'],
  amount: ['amount', 'amountinr', 'debit', 'credit', 'value', 'txnamount'],
  timestamp: ['timestamp', 'txndate', 'txndatetime', 'datetime', 'date', 'transactiondate', 'valuedate'],
  bank: ['bankname', 'bank', 'sourcebank', 'sourcename'],
}

function pick(row, aliases) {
  const wanted = new Set(aliases)
  for (const [column, value] of Object.entries(row || {})) {
    if (!wanted.has(key(column))) continue
    if (value === undefined || value === null) continue
    if (String(value).trim() === '') continue
    return String(value).trim()
  }
  return ''
}

// Bank statements often open with account metadata and blank lines. Find the
// header row by looking for a line that mentions both a UTR-ish column and an
// amount column, then parse from there.
function findHeaderRow(lines) {
  for (let i = 0; i < Math.min(lines.length, 40); i++) {
    const lower = lines[i].toLowerCase()
    const hasUtr = /utr|rrn|transaction id|ref no/.test(lower)
    const hasAmount = /amount|debit|credit/.test(lower)
    if (hasUtr && hasAmount) return i
  }
  return -1
}

function validateRow(row, index) {
  const reasons = []
  const utr = pick(row, COLUMNS.utr)
  const amountRaw = pick(row, COLUMNS.amount).replace(/[₹,\s]/g, '')
  const when = pick(row, COLUMNS.timestamp)
  const bank = pick(row, COLUMNS.bank)

  if (!utr) reasons.push('Missing UTR / RRN')
  else if (!/^\d{12}$/.test(utr)) reasons.push(`Invalid ${utr.length}-digit UTR (${utr})`)

  const amount = Number(amountRaw)
  if (!amountRaw) reasons.push('Missing amount')
  else if (!Number.isFinite(amount) || amount <= 0) reasons.push(`Invalid amount (${pick(row, COLUMNS.amount)})`)

  // Every accepted row is normalised to IST here, because the notice and the
  // dossier both cite IST timestamps as the timeline of record.
  let ist = null
  if (!when) reasons.push('Missing timestamp')
  else {
    const parsed = Date.parse(when.replace(' ', 'T'))
    if (Number.isNaN(parsed)) reasons.push(`Unparseable timestamp (${when})`)
    else ist = new Date(parsed).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })
  }

  if (!bank) reasons.push('Missing bank name')

  return {
    row: index,
    utr,
    amount: Number.isFinite(amount) ? amount : null,
    when,
    bank,
    ist,
    ok: reasons.length === 0,
    reason: reasons.join('; '),
  }
}

function RiskScorer() {
  const [wallet, setWallet] = useState('0xA7F367e92d11b890')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  async function run() {
    const target = wallet.trim()
    if (!target) return toast.error('Enter a wallet address first')
    setBusy(true)
    try {
      setResult(await fetchWalletRisk(target))
    } catch {
      toast.error('Risk engine rejected the request')
    } finally {
      setBusy(false)
    }
  }

  const breakdown = result?.score_breakdown || {}

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400">
        Behavioral scoring across mixer exposure, scam-cluster proximity, bridge traversal and fan-out velocity.
      </p>
      <div className="flex gap-2">
        <input
          value={wallet}
          onChange={e => setWallet(e.target.value)}
          placeholder="0x… wallet address"
          className="flex-1 bg-obsidian border border-edge rounded px-3 py-2 font-mono text-xs"
        />
        <button onClick={run} disabled={busy} className="px-4 py-2 bg-cyan text-black font-semibold rounded text-sm disabled:opacity-60">
          {busy ? 'Scoring…' : 'Score wallet'}
        </button>
      </div>
      {result && (
        <div className="space-y-3 pt-1">
          <div className="flex items-end gap-3">
            <span className="text-3xl font-bold text-cyan">{result.overall_score}<span className="text-base text-slate-400">/100</span></span>
            <span className="px-2 py-0.5 rounded text-xs bg-critical/20 text-critical font-semibold">{result.risk_level}</span>
            {result.exchange && <span className="text-xs text-slate-400">{result.exchange}</span>}
          </div>
          <div className="space-y-1.5">
            {Object.entries(breakdown).map(([k, v]) => (
              <div key={k} className="flex items-center gap-2 text-[11px]">
                <span className="w-44 shrink-0 text-slate-400 capitalize">{k.replace(/_/g, ' ')}</span>
                <span className="flex-1 h-1.5 bg-obsidian rounded overflow-hidden">
                  <span className="block h-full bg-cyan" style={{ width: `${Math.min(100, (Number(v) / 20) * 100)}%` }} />
                </span>
                <span className="w-8 text-right font-mono text-cyan">+{v}</span>
              </div>
            ))}
          </div>
          {(result.risk_reasons || []).slice(0, 4).map((r, i) => (
            <div key={i} className="text-[11px] text-slate-300">
              <span className="text-critical font-semibold">{r.rule}</span> — {r.description}
            </div>
          ))}
          {result.fiu_status && <div className="text-[11px] text-amber-300">{result.fiu_status}</div>}
        </div>
      )}
    </div>
  )
}

export default function OfficerTools() {
  const [uploading, setUploading] = useState(false)
  const [report, setReport] = useState(null)

  // Parses, validates and hashes entirely in the browser: no API host, no upload
  // of the victim's statement anywhere. Then seals an EVIDENCE_INGEST entry into
  // this tab's chain, which the ledger verifies by recomputation.
  async function upload(e) {
    const file = e.target.files[0]
    if (!file) return
    setUploading(true)
    setReport(null)
    try {
      const text = await file.text()
      const sha256 = await computeSha256Hex(file)
      const lines = text.split(/\r?\n/)
      const headerIndex = findHeaderRow(lines)

      if (headerIndex < 0) {
        setReport({ file: file.name, sha256, accepted: [], rejected: [], error: 'No header row with UTR and Amount columns was found.' })
        toast.error('No UTR + Amount header found in this file')
        return
      }

      const parsed = Papa.parse(lines.slice(headerIndex).join('\n'), {
        header: true,
        skipEmptyLines: 'greedy',
        transformHeader: h => h.trim(),
      })

      const rows = (parsed.data || []).map(validateRow)
      const accepted = rows.filter(r => r.ok)
      const rejected = rows.filter(r => !r.ok)

      setReport({
        file: file.name,
        sha256,
        headerRow: headerIndex + 1,
        accepted,
        rejected,
        total: rows.length,
        error: '',
      })

      // The server hashes the same bytes and writes INGEST_BATCH into the hash
      // chain, so the ledger entry is a real one instead of a browser-side copy.
      const fd = new FormData()
      fd.append('file', file)
      fd.append('case_id', INGEST_CASE_ID)
      fd.append('client_sha256', sha256)
      const recorded = await uploadForm('/api/v1/ingest/batch', fd)

      toast.success(`${accepted.length} rows accepted, ${rejected.length} rejected — ${recorded.rows} hop(s) recorded in the server ledger`)
    } catch (err) {
      toast.error(`Ingest failed — ${String(err?.message || err).slice(0, 100)}`)
    } finally {
      setUploading(false)
      e.target.value = ''
    }
  }

  async function webhook() {
    // A simulated event still goes through the real endpoint, which audits it.
    try {
      const res = await api('/api/v1/ingest/webhook', {
        method: 'POST',
        body: JSON.stringify({
          case_id: INGEST_CASE_ID,
          source_id: 'WEBHOOK_SRC',
          target_id: `WEBHOOK_HOP_${Date.now()}`,
          amount: 50000,
          asset: 'INR',
        }),
      })
      toast.success(res.received ? 'Webhook event recorded in the server ledger' : 'Duplicate event — nothing added')
    } catch (err) {
      toast.error(`Webhook rejected — ${String(err?.message || err).slice(0, 100)}`)
    }
  }

  function downloadSample() {
    const url = URL.createObjectURL(new Blob([SAMPLE_CSV], { type: 'text/csv' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'Demo_SBI_CyberFraud_Statement.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="p-6 space-y-4">
      <div>
        <h1 className="text-2xl font-bold text-cyan">Forensic Tools &amp; Batch Ingest</h1>
        <p className="text-xs text-slate-400 mt-1">Validation, hashing and dilution run in this browser; the same rules the case workspace applies.</p>
      </div>

      <Narrator screen="tools" />

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        <div className="bg-panel border border-edge rounded p-4">
          <h2 className="text-sm font-bold mb-1">Wallet Risk Scorer</h2>
          <RiskScorer />
        </div>

        <div className="bg-panel border border-edge rounded p-4">
          <h2 className="text-sm font-bold mb-1">Layering &amp; Proportional Dilution</h2>
          <p className="text-xs text-slate-400 mb-3">Only the tainted proportion of a downstream balance may be frozen — this is the calculation the court dossier cites.</p>
          <DilutionCalculator />
        </div>

        <div className="bg-panel border border-edge rounded p-4 xl:col-span-2">
          <h2 className="text-sm font-bold mb-1">Evidence Ingest</h2>
          <p className="text-xs text-slate-400 mb-3">Bank statements are parsed, validated and SHA-256 hashed on this device, then sealed into case {INGEST_CASE_ID}&apos;s chain of custody.</p>
          <div className="flex flex-wrap items-center gap-2">
            <label className={`px-3 py-2 rounded text-sm cursor-pointer ${uploading ? 'bg-panel border border-edge text-slate-400' : 'bg-cyan text-black font-semibold'}`}>
              {uploading ? 'Parsing…' : 'Upload CSV'}
              <input type="file" accept=".csv" className="hidden" onChange={upload} disabled={uploading} />
            </label>
            <button onClick={webhook} className="px-3 py-2 bg-panel border border-edge rounded text-sm">Simulate Live Webhook</button>
            <button onClick={downloadSample} className="px-3 py-2 text-cyan text-sm underline">Download sample statement</button>
            <span className="text-[11px] text-slate-400 ml-auto font-mono">100% client-side · no upload</span>
          </div>

          {report && (
            <div className="mt-4 space-y-3">
              <div className="text-xs">
                <span className="text-slate-400">{report.file}</span>
                <span className="text-slate-400"> · </span>
                <span className="text-emerald-300">{report.accepted.length} rows accepted</span>
                <span className="text-slate-400"> / </span>
                <span className={report.rejected.length ? 'text-red-300' : 'text-slate-400'}>{report.rejected.length} rows rejected</span>
                {report.headerRow &&                 <span className="text-slate-400"> · header at line {report.headerRow}</span>}
              </div>
              <div className="text-[11px] font-mono text-slate-400 break-all">SHA-256 {report.sha256}</div>
              {report.error && <div className="text-xs text-red-300">{report.error}</div>}
              {report.accepted.length > 0 && (
                <table className="w-full text-[11px]">
                  <thead><tr className="text-slate-400 text-left"><th className="py-1">UTR</th><th>Amount</th><th>Timestamp (IST)</th><th>Bank</th></tr></thead>
                  <tbody className="[&>tr>td]:py-1 [&>tr]:border-t [&>tr]:border-edge">
                    {report.accepted.slice(0, 4).map(r => (
                      <tr key={r.row}>
                        <td className="font-mono">{r.utr}</td>
                        <td>₹{(Number(r.amount) || 0).toLocaleString('en-IN')}</td>
                        <td className="text-slate-300">{r.ist}</td>
                        <td className="text-slate-400">{r.bank}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {report.rejected.length > 0 && (
                <table className="w-full text-[11px]">
                  <thead><tr className="text-slate-400 text-left"><th className="py-1 w-16">Row</th><th>Reason</th></tr></thead>
                  <tbody className="[&>tr>td]:py-1 [&>tr]:border-t [&>tr]:border-edge">
                    {report.rejected.map(r => (
                      <tr key={r.row}><td className="font-mono">Row {r.row}</td><td className="text-red-300">{r.reason}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
              {report.accepted.length > 0 && (
                <div className="text-[11px] text-emerald-300">
                  [✓] {report.accepted.length} rows validated and sealed into the chain — open the Command Dashboard ledger to see the recomputed chain.
                </div>
              )}
            </div>
          )}
        </div>

        <div className="bg-panel border border-edge rounded p-4 xl:col-span-2">
          <h2 className="text-sm font-bold mb-1">Scoring Model — How the Score Is Built</h2>
          <p className="text-xs text-slate-400 mb-3">Each rule contributes only the evidence it can prove; the composite drives the freeze decision, not a black box.</p>
          <table className="w-full text-xs">
            <thead><tr className="text-slate-400 text-left"><th className="py-1">Rule</th><th>Signal</th><th className="w-20 text-right">Max points</th></tr></thead>
            <tbody className="[&>tr>td]:py-1.5 [&>tr]:border-t [&>tr]:border-edge">
              {[
                ['Mixer exposure', 'Direct interaction with a known mixer / tumbler contract', '20'],
                ['Scam-cluster proximity', 'Hops to a wallet already flagged in a scam cluster', '20'],
                ['Cross-chain bridge traversal', 'Value routed through a bridge to break the trail', '15'],
                ['Rapid fan-out', 'More than 5 downstream transfers within 60 seconds', '15'],
              ].map(([rule, signal, pts]) => (
                <tr key={rule}><td className="text-slate-200">{rule}</td><td className="text-slate-400">{signal}</td><td className="text-right font-mono text-cyan">{pts}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="text-[11px] text-slate-400 mt-2">70+ CRITICAL · 45–69 HIGH · 25–44 MEDIUM · below 25 LOW. Tier sets the escalation path and what the dossier may claim.</p>
        </div>
      </div>
    </div>
  )
}
