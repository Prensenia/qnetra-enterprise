'use client'
import { useEffect, useRef, useState } from 'react'
import Papa from 'papaparse'
import { api, uploadForm, fetchWalletRisk, fetchWalletHops, fetchOnchainTransfers } from '../../../lib/api'
import { computeSha256Hex } from '../../../hooks/useFileIngest'
import DilutionCalculator from '../../../components/organs/DilutionCalculator'
import ErrorBanner from '../../../components/ErrorBanner'
import Narrator from '../../../components/Narrator'
import { toast } from 'sonner'

const SAMPLE_CSV = `source_id,target_id,amount,asset,timestamp,utr,bank_name
SBI_ACC_001,WAZIRX_ESCROW_01,470000,INR,2026-09-08T10:31:04+05:30,420192830192,State Bank of India
SBI_ACC_001,HDFC_MULE_01,120000,INR,2026-09-08T10:31:40+05:30,420192830193,State Bank of India
SBI_ACC_001,HDFC_MULE_02,80000,INR,2026-09-08T10:32:10+05:30,420192830194,HDFC Bank
SBI_ACC_001,HDFC_MULE_03,45000,INR,2026-09-08T10:32:44+05:30,420192830195,HDFC Bank
SBI_ACC_001,ICICI_MULE_01,15000,INR,2026-09-08T10:33:02+05:30,420192830196,ICICI Bank
`

/**
 * @typedef {{ row: number, utr: string, amount: number | null, when: string, bank: string, ist: string | null, ok: boolean, warnings?: string[], reason: string }} ValidatedRow
 * @typedef {{ score?: number, risk_level?: string, score_breakdown?: Record<string, unknown>, rule_points?: Array<{ rule?: string, description?: string, points?: number | string }>, totals?: Record<string, unknown>, score_basis?: string, case_id?: string, source?: string }} RiskResult
 * @typedef {{ edges?: Array<{ id?: string, verification_status?: string, evidence_id?: string, hop?: number }> }} HopData
 * @typedef {{ case_id: string, title?: string, scam_type?: string }} CaseOption
 * @typedef {{ file: string, sha256: string, headerRow?: number, accepted: ValidatedRow[], rejected: ValidatedRow[], total?: number, error: string, serverSha?: string, serverRows?: number }} IngestReport
 */

/** @param {unknown} value @returns {string} */
const key = value => String(value || '').toLowerCase().replace(/[^a-z]/g, '')

const COLUMNS = {
  source: ['sourceid', 'source'],
  target: ['targetid', 'target'],
  utr: ['utr', 'utrnumber', 'utrno', 'rrn', 'transactionid', 'refno'],
  amount: ['amount', 'amountinr', 'debit', 'credit', 'value', 'txnamount'],
  timestamp: ['timestamp', 'txndate', 'txndatetime', 'datetime', 'date', 'transactiondate', 'valuedate'],
  bank: ['bankname', 'bank', 'sourcebank', 'sourcename'],
}

// One map per supported bank, matching the server's BANK_COLUMN_MAPS so the
// preview table and the stored rows use the same canonical columns.
/** @type {Record<string, Record<string, string>>} */
const BANK_COLUMN_MAPS = {
  sbi: { 'txn date': 'timestamp', 'utr number': 'utr', 'amount (inr)': 'amount', 'debit account no': 'source_id', 'credit account no': 'target_id' },
  hdfc: { date: 'timestamp', 'chq./ref.no.': 'utr', amount: 'amount', 'from account': 'source_id', 'to account': 'target_id' },
  icici: { 'transaction date': 'timestamp', 'cheque/ref. no.': 'utr', 'amount (inr)': 'amount', 'from account': 'source_id', 'to account': 'target_id' },
  axis: { 'tran date': 'timestamp', 'cheque no.': 'utr', 'amount (inr)': 'amount', 'debit account': 'source_id', 'credit account': 'target_id' },
  pnb: { 'txn date': 'timestamp', utr: 'utr', amount: 'amount', 'from account': 'source_id', 'to account': 'target_id' },
}

/** @param {Record<string, unknown>} row @returns {string} */
function detectBank(row) {
  const columns = new Set(Object.keys(row || {}).map(column => String(column).trim().toLowerCase()))
  let best = ''
  let bestHits = 0
  for (const [name, mapping] of Object.entries(BANK_COLUMN_MAPS)) {
    const hits = Object.keys(mapping).filter(key => columns.has(key)).length
    if (hits > bestHits) {
      best = name
      bestHits = hits
    }
  }
  return bestHits >= 3 ? best : ''
}

/** @param {Record<string, unknown>} row @param {Record<string, string>} mapping @returns {Record<string, unknown>} */
function applyBankMap(row, mapping) {
  /** @type {Record<string, unknown>} */
  const out = {}
  for (const [column, value] of Object.entries(row || {})) {
    const lower = String(column).trim().toLowerCase()
    if (lower in mapping && !(mapping[lower] in (row || {}))) out[mapping[lower]] = value
    else if (mapping[lower] && Object.keys(row || {}).some(key => key.trim().toLowerCase() === mapping[lower])) continue
    else out[column] = value
  }
  return out
}

/** @param {Record<string, unknown> | null | undefined} row @param {string[]} aliases @returns {string} */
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
// header row by looking for an amount column plus a reference or party column;
// the server does not require a UTR column, so a canonical CSV without one is valid.
/** @param {string[]} lines @returns {number} */
function findHeaderRow(lines) {
  for (let i = 0; i < Math.min(lines.length, 40); i++) {
    const lower = lines[i].toLowerCase()
    const hasAmount = /amount|debit|credit|value/.test(lower)
    const hasParty = /utr|rrn|transaction id|ref no|source|debit account|from account/.test(lower)
    if (hasAmount && hasParty) return i
  }
  return -1
}

/** @param {Record<string, unknown>} row @param {number} index @returns {ValidatedRow} */
function validateRow(row, index) {
  /** @type {string[]} */
  const errors = []
  /** @type {string[]} */
  const warnings = []
  const source = pick(row, COLUMNS.source)
  const target = pick(row, COLUMNS.target)
  const utr = pick(row, COLUMNS.utr)
  const amountRaw = pick(row, COLUMNS.amount).replace(/[₹,\s]/g, '')
  const when = pick(row, COLUMNS.timestamp)
  const bank = pick(row, COLUMNS.bank)

  // The server refuses the whole file for a bad source, target or amount.
  if (!source) errors.push('Missing source_id or source')
  if (!target) errors.push('Missing target_id or target')
  const amount = Number(amountRaw)
  if (!amountRaw) errors.push('Missing amount')
  else if (!Number.isFinite(amount) || amount <= 0) errors.push(`Invalid amount (${pick(row, COLUMNS.amount)})`)

  // A missing or odd UTR, time or bank name is stored as alleged by the server,
  // so these are warnings, not rejections.
  if (!utr) warnings.push('Missing UTR / RRN — stored as alleged')
  else if (!/^\d{12}$/.test(utr)) warnings.push(`Invalid ${utr.length}-digit UTR (${utr}) — stored as alleged`)
  let ist = null
  if (!when) warnings.push('Missing timestamp — stored as alleged')
  else {
    const parsed = Date.parse(when.replace(' ', 'T'))
    if (Number.isNaN(parsed)) warnings.push(`Unparseable timestamp (${when}) — stored as alleged`)
    else ist = new Date(parsed).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })
  }
  if (!bank) warnings.push('Missing bank name — stored as alleged')

  return {
    row: index,
    utr,
    amount: Number.isFinite(amount) ? amount : null,
    when,
    bank,
    ist,
    ok: errors.length === 0,
    warnings,
    reason: [...errors, ...warnings].join('; '),
  }
}

function OnchainLookup() {
  const [address, setAddress] = useState('')
  const [chain, setChain] = useState('ethereum')
  const [result, setResult] = useState(/** @type {Record<string, any> | null} */ (null))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // Keyless public lookup: the server says which provider answered and whether a
  // key was used, so a keyless read is never shown as a keyed one.
  async function run() {
    const target = address.trim()
    if (!target) return toast.error('Enter an address first')
    setBusy(true)
    setError('')
    try {
      setResult(await fetchOnchainTransfers(target, chain, 10))
    } catch (err) {
      setResult(null)
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setBusy(false)
    }
  }

  const transfers = Array.isArray(result?.transfers) ? result.transfers : []
  return (
    <div className="space-y-2 text-xs">
      <p className="text-slate-400">Keyless public on-chain lookup (Ethplorer for Ethereum, TronGrid with Tronscan backup for TRON). The server reports the provider and key source; no balance or score is invented. Crypto tracing is live, not yet proven on a real case.</p>
      <div className="flex gap-2 flex-wrap">
        <input value={address} onChange={e => setAddress(e.target.value)} placeholder="Address" aria-label="On-chain address" className="flex-1 min-w-[12rem] bg-obsidian border border-edge rounded px-3 py-2 font-mono text-xs" />
        <select value={chain} onChange={e => setChain(e.target.value)} aria-label="Chain" className="bg-obsidian border border-edge rounded px-3 py-2 text-xs">
          <option value="ethereum">Ethereum</option>
          <option value="tron">TRON</option>
        </select>
        <button onClick={run} disabled={busy} className="px-3 py-2 bg-cyan text-black font-semibold rounded text-sm disabled:opacity-60">{busy ? 'Fetching…' : 'Fetch transfers'}</button>
      </div>
      {error && <ErrorBanner title="On-chain lookup failed" message={error} onRetry={run} retrying={busy} />}
      {result && (
        <div className="space-y-1">
          <div className={result.available ? 'text-emerald-300' : 'text-amber-300'}>
            {result.available ? `${result.count} transfer(s)` : `Not available: ${result.error || 'unknown error'}`} · provider {result.provider || 'none'} · key source {result.key_source || 'none'}{result.cached ? ' · cached' : ''}
          </div>
          {result.detail && <div className="text-slate-400">{result.detail}</div>}
          {transfers.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead><tr className="text-slate-400 text-left"><th>Tx</th><th>From</th><th>To</th><th>Amount</th><th>Time</th></tr></thead>
                <tbody className="[&>tr>td]:py-1 [&>tr]:border-t [&>tr]:border-edge">
                  {transfers.slice(0, 5).map((tx, i) => (
                    <tr key={`${tx.tx_hash || i}`}>
                      <td className="font-mono text-slate-300">{String(tx.tx_hash || '').slice(0, 10)}</td>
                      <td className="font-mono text-slate-400">{String(tx.from || '').slice(0, 10)}</td>
                      <td className="font-mono text-slate-400">{String(tx.to || '').slice(0, 10)}</td>
                      <td className="text-slate-200">{tx.amount} {tx.token}</td>
                      <td className="text-slate-400">{tx.timestamp}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function RiskScorer() {
  const [wallet, setWallet] = useState('')
  const [result, setResult] = useState(/** @type {RiskResult | null} */ (null))
  const [hops, setHops] = useState(/** @type {HopData | null} */ (null))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function run() {
    const target = wallet.trim()
    if (!target) return toast.error('Enter a wallet address first')
    setBusy(true)
    setError('')
    try {
      const scored = await fetchWalletRisk(target)
      setResult(scored)
      // The hop view carries the verification status, exhibit and depth the
      // server computed, so this table is not a client guess.
      setHops(await fetchWalletHops(target))
    } catch (err) {
      setResult(null)
      setHops(null)
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setBusy(false)
    }
  }

  const scored = typeof result?.score === 'number'
  const breakdown = result?.score_breakdown || {}
  const rulePoints = result && Array.isArray(result.rule_points) ? result.rule_points : []
  const hopEdges = hops?.edges || []
  const totals = result?.totals || {}

  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400">
        The server scores the wallet from the stored trail. With no live chain feed it returns UNSCORED, and this screen shows that text, not a number.
      </p>
      <div className="flex gap-2">
        <input
          value={wallet}
          onChange={e => setWallet(e.target.value)}
          placeholder="Wallet address"
          aria-label="Wallet address"
          className="flex-1 bg-obsidian border border-edge rounded px-3 py-2 font-mono text-xs"
        />
        <button onClick={run} disabled={busy} className="px-4 py-2 bg-cyan text-black font-semibold rounded text-sm disabled:opacity-60">
          {busy ? 'Scoring…' : 'Score wallet'}
        </button>
      </div>
      {error && <ErrorBanner title="Risk engine did not answer" message={error} onRetry={run} retrying={busy} />}
      {result && (
        <div className="space-y-3 pt-1">
          <div className="flex items-end gap-3 flex-wrap">
            {scored
              ? <span className="text-3xl font-bold text-cyan">{result.score}<span className="text-base text-slate-400">/100</span></span>
              : <span className="text-sm font-bold text-amber-300 break-words">{result.score || 'UNSCORED — NO LIVE ON-CHAIN FEED'}</span>}
            {/* A known-good wallet is CLEARED, not UNSCORED; show the server's own level. */}
            <span className="px-2 py-0.5 rounded text-xs bg-critical/20 text-critical font-semibold">{result.risk_level || 'UNSCORED'}</span>
          </div>
          {result.score_basis && <div className="text-xs text-slate-400">Basis: {result.score_basis}</div>}
          {(result.case_id || result.source) && (
            <div className="text-xs text-slate-400">
              {result.case_id ? `Case: ${result.case_id}` : 'No stored case names this wallet'}{result.source ? ` · source: ${result.source}` : ''}
            </div>
          )}
          <div className="text-xs text-slate-400">
            Server taint totals — INR: {Number.isFinite(Number(totals.INR)) ? Number(totals.INR).toLocaleString('en-IN') : 'not reported'} ·
            USDT: {Number.isFinite(Number(totals.USDT)) ? Number(totals.USDT).toLocaleString('en-IN') : 'not reported'}
          </div>
          <div className="space-y-1.5">
            {rulePoints.length > 0 && rulePoints.map((item, index) => (
              <div key={`${item.rule}-${index}`} className="text-xs text-slate-300">
                {item.rule}: <span className="font-mono text-cyan">+{Number(item.points) || 0} pts</span>
                {item.description && <span className="text-slate-500"> — {item.description}</span>}
              </div>
            ))}
            {rulePoints.length === 0 && Object.entries(breakdown).map(([k, v]) => (
              <div key={k} className="text-xs text-slate-300 capitalize">
                {k.replace(/_/g, ' ')}: <span className="font-mono text-cyan">{typeof v === 'number' ? `+${v}` : typeof v === 'boolean' ? (v ? 'flag only, no points' : 'not present') : String(v)}</span>
              </div>
            ))}
          </div>
          {hops && hopEdges.length === 0 && (
            <div className="text-xs text-slate-400">No stored edges returned for this wallet.</div>
          )}
          {hopEdges.length > 0 && (
            <div className="text-xs">
              <div className="font-bold text-slate-300 mb-1">Traced chain (server)</div>
              <div className="overflow-x-auto">
              <table className="w-full">
                <thead><tr className="text-slate-400 text-left"><th className="py-1">Edge</th><th>Status</th><th>Exhibit</th><th>Step</th></tr></thead>
                <tbody className="[&>tr>td]:py-1 [&>tr]:border-t [&>tr]:border-edge">
                  {hopEdges.slice(0, 10).map(edge => (
                    <tr key={edge.id}>
                      <td className="font-mono text-slate-300">{String(edge.id).slice(0, 10)}</td>
                      <td className={edge.verification_status === 'confirmed' ? 'text-emerald-300' : 'text-amber-300'}>{edge.verification_status || 'alleged'}</td>
                      <td className="font-mono text-slate-400">{edge.evidence_id || 'none'}</td>
                      <td className="text-slate-300">{edge.hop ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default function OfficerTools() {
  const [cases, setCases] = useState(/** @type {CaseOption[]} */ ([]))
  const [caseId, setCaseId] = useState('')
  const [manualCase, setManualCase] = useState('')
  const [uploading, setUploading] = useState(false)
  const [report, setReport] = useState(/** @type {IngestReport | null} */ (null))
  const [uploadError, setUploadError] = useState('')
  const lastFile = useRef(/** @type {File | null} */ (null))
  const chosenCase = caseId || manualCase.trim()
  const warnedCount = report ? report.accepted.filter(r => (r.warnings || []).length > 0).length : 0
  const flaggedRows = report
    ? [
        ...report.accepted.filter(r => (r.warnings || []).length > 0).map(r => ({ ...r, level: 'warning' })),
        ...report.rejected.map(r => ({ ...r, level: 'rejected' })),
      ].sort((a, b) => a.row - b.row)
    : []

  useEffect(() => {
    let cancelled = false
    api('/api/v1/citizen/cases')
      .then(rows => { if (!cancelled) setCases(Array.isArray(rows) ? rows : []) })
      .catch(() => { if (!cancelled) setCases([]) })
    return () => { cancelled = true }
  }, [])

  /** @param {File | null | undefined} file */
  async function uploadFile(file) {
    if (!file) return
    if (!chosenCase) {
      toast.error('Select or enter a case before uploading')
      return
    }
    setUploading(true)
    setReport(null)
    setUploadError('')
    try {
      const text = await file.text()
      const sha256 = await computeSha256Hex(file)
      const lines = text.split(/\r?\n/)
      const headerIndex = findHeaderRow(lines)

      if (headerIndex < 0) {
        setReport({ file: file.name, sha256, accepted: [], rejected: [], error: 'No header row with UTR and Amount columns was found.' })
        return
      }

      const parsed = Papa.parse(lines.slice(headerIndex).join('\n'), {
        header: true,
        skipEmptyLines: 'greedy',
        transformHeader: h => h.trim(),
      })

      // A bank's own header names are mapped to the canonical schema before the
      // preview, and the bank name is sent so the server maps the stored rows too.
      const bank = detectBank((parsed.data || [])[0] || {})
      const rows = (parsed.data || []).map((row, index) => validateRow(bank ? applyBankMap(row, BANK_COLUMN_MAPS[bank]) : row, index))
      const accepted = rows.filter(r => r.ok)
      const rejected = rows.filter(r => !r.ok)

      setReport({ file: file.name, sha256, headerRow: headerIndex + 1, accepted, rejected, total: rows.length, error: '' })

      // The server hashes the same bytes and writes the evidence row and the
      // audit entry, so the values below are the server's own answer.
      const fd = new FormData()
      fd.append('file', file)
      fd.append('case_id', chosenCase)
      fd.append('client_sha256', sha256)
      if (bank) fd.append('bank', bank)
      const recorded = await uploadForm('/api/v1/ingest/batch', fd)
      setReport(prev => prev && ({ ...prev, serverSha: recorded.sha256 || '', serverRows: recorded.rows }))
      toast.success(`${accepted.length} rows accepted, ${rejected.length} rejected — ${recorded.rows} hop(s) stored`)
    } catch (err) {
      setUploadError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setUploading(false)
    }
  }

  /** @param {import('react').ChangeEvent<HTMLInputElement>} e */
  async function upload(e) {
    const file = e.target.files?.[0] || null
    lastFile.current = file || null
    await uploadFile(file)
    e.target.value = ''
  }

  async function webhook() {
    if (!chosenCase) {
      toast.error('Select or enter a case before sending an event')
      return
    }
    try {
      const res = await api('/api/v1/ingest/webhook', {
        method: 'POST',
        body: JSON.stringify({
          case_id: chosenCase,
          source_id: 'WEBHOOK_SRC',
          target_id: `WEBHOOK_HOP_${Date.now()}`,
          amount: 10000,
          asset: 'INR',
        }),
      })
      toast.success(res.received ? 'Webhook event recorded in the server ledger' : 'Duplicate event — nothing added')
    } catch (err) {
      toast.error(`Webhook rejected — ${String(err instanceof Error ? err.message : err).slice(0, 100)}`)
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
        <p className="text-xs text-slate-400 mt-1">Validation and hashing run in this browser; the stored digest and row count come back from the server.</p>
      </div>

      <Narrator screen="tools" />

      <div className="bg-panel border border-edge rounded p-4">
        <h2 className="text-sm font-bold mb-1">Case for this action</h2>
        <p className="text-xs text-slate-400 mb-2">No case is pre-selected. Choose one from the queue or enter its id before any upload or event.</p>
        <div className="flex flex-wrap gap-2">
          <select value={caseId} onChange={e => setCaseId(e.target.value)} className="bg-obsidian border border-edge rounded px-3 py-2 text-xs min-w-[16rem]" aria-label="Select a case">
            <option value="">Select a case…</option>
            {cases.map(c => <option key={c.case_id} value={c.case_id}>{c.case_id} — {c.title || c.scam_type || 'case'}</option>)}
          </select>
          <input value={manualCase} onChange={e => setManualCase(e.target.value)} placeholder="or enter a case id" className="bg-obsidian border border-edge rounded px-3 py-2 text-xs font-mono" aria-label="Case id" />
        </div>
        <div className="text-xs mt-2 text-slate-300">Chosen case: <span className="font-mono">{chosenCase || 'none'}</span></div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        <div className="bg-panel border border-edge rounded p-4">
          <h2 className="text-sm font-bold mb-1">Wallet Risk Scorer</h2>
          <RiskScorer />
        </div>

        <div className="bg-panel border border-edge rounded p-4">
          <h2 className="text-sm font-bold mb-1">Layering &amp; Proportional Dilution</h2>
          <p className="text-xs text-slate-400 mb-3">Only the tainted proportion of a downstream balance may be frozen. The server computes that proportion for the dossier.</p>
          <DilutionCalculator />
        </div>

        <div className="bg-panel border border-edge rounded p-4 xl:col-span-2">
          <h2 className="text-sm font-bold mb-1">On-chain Lookup (keyless)</h2>
          <OnchainLookup />
        </div>

        <div className="bg-panel border border-edge rounded p-4 xl:col-span-2">
          <h2 className="text-sm font-bold mb-1">Evidence Ingest</h2>
          <p className="text-xs text-slate-400 mb-3">The statement is parsed here, then uploaded to {chosenCase || 'the chosen case'}; the server stores the bytes and returns the digest it recorded.</p>
          <div className="flex flex-wrap items-center gap-2">
            <label className={`px-3 py-2 rounded text-sm cursor-pointer ${uploading || !chosenCase ? 'bg-panel border border-edge text-slate-400' : 'bg-cyan text-black font-semibold'}`}>
              {uploading ? 'Uploading…' : 'Upload CSV'}
              <input type="file" accept=".csv" className="hidden" onChange={upload} disabled={uploading || !chosenCase} />
            </label>
            <button onClick={webhook} disabled={!chosenCase} className="px-3 py-2 bg-panel border border-edge rounded text-sm disabled:opacity-50">Simulate Live Webhook</button>
            <button onClick={downloadSample} className="px-3 py-2 text-cyan text-sm underline">Download sample statement</button>
          </div>

          {uploadError && (
            <div className="mt-3">
              <ErrorBanner
                title="Upload failed"
                message={uploadError}
                retrying={uploading}
                onRetry={async () => { if (lastFile.current) await uploadFile(lastFile.current) }}
              />
            </div>
          )}

          {report && (
            <div className="mt-4 space-y-3">
              <div className="text-xs">
                <span className="text-slate-400">{report.file}</span>
                <span className="text-slate-400"> · </span>
                <span className="text-emerald-300">{report.accepted.length} rows accepted</span>
                <span className="text-slate-400"> · </span>
                <span className={warnedCount ? 'text-amber-300' : 'text-slate-400'}>{warnedCount} rows with warnings</span>
                <span className="text-slate-400"> / </span>
                <span className={report.rejected.length ? 'text-red-300' : 'text-slate-400'}>{report.rejected.length} rows rejected</span>
                {report.headerRow && <span className="text-slate-400"> · header at line {report.headerRow}</span>}
              </div>
              <div className="text-xs font-mono text-slate-400 break-all">Client digest: {report.sha256}</div>
              {report.serverSha && (
                <div className="text-xs border border-edge rounded p-2 space-y-0.5">
                  <div className="text-slate-400">Server digest</div>
                  <div className="font-mono text-emerald-300 break-all">{report.serverSha}</div>
                  <div className="text-slate-400">Hops stored: {report.serverRows}</div>
                </div>
              )}
              {report.error && <div className="text-xs text-red-300">{report.error}</div>}
              {report.accepted.length > 0 && (
                <div className="overflow-x-auto">
                <table className="w-full text-xs">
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
                </div>
              )}
              {flaggedRows.length > 0 && (
                <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead><tr className="text-slate-400 text-left"><th className="py-1 w-16">Row</th><th className="w-20">Status</th><th>Reason</th></tr></thead>
                  <tbody className="[&>tr>td]:py-1 [&>tr]:border-t [&>tr]:border-edge">
                    {flaggedRows.map(r => (
                      <tr key={r.row}><td className="font-mono">Row {r.row}</td><td className={r.level === 'rejected' ? 'text-red-300' : 'text-amber-300'}>{r.level}</td><td className={r.level === 'rejected' ? 'text-red-300' : 'text-amber-300'}>{r.reason}</td></tr>
                    ))}
                  </tbody>
                </table>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="bg-panel border border-edge rounded p-4 xl:col-span-2">
          <h2 className="text-sm font-bold mb-1">Scoring Basis</h2>
          <p className="text-xs text-slate-400">
            The server sends the score, the rule breakdown and the basis with every answer. With no live on-chain feed the answer is UNSCORED — NO LIVE ON-CHAIN FEED, and this screen does not replace it with a number.
          </p>
        </div>
      </div>
    </div>
  )
}
