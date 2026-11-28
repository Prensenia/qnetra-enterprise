'use client'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'next/navigation'
import { toast } from 'sonner'
import { useFileIngest } from '../../../../hooks/useFileIngest'
import { api, fetchWalletHops, fetchWalletRisk, calculateDilution, exportBsaPdf, fetchCaseAuditTrail, appendEvidenceToLedger } from '../../../../lib/api'
import GraphCanvas from '../../../../components/organs/GraphCanvas'
import Narrator from '../../../../components/Narrator'
import RiskInspectorDrawer from '../../../../components/organs/RiskInspectorDrawer'
import DilutionCalculator from '../../../../components/organs/DilutionCalculator'
import TimelineOrgan from '../../../../components/organs/TimelineOrgan'
import AuditTrailTable from '../../../../components/organs/AuditTrailTable'
import SearchFilterBar from '../../../../components/organs/SearchFilterBar'
import AssistiveCoPilot from '../../../../components/organs/AssistiveCoPilot'
import { taintedByAsset } from '../../../../lib/taint'
import { verifyChain } from '../../../../lib/chain'
import { sessionGet } from '../../../../lib/session'
import { useDemoMode } from '../../../../context/DemoModeContext'

// Canonical sample statement (mirrors docs/Demo_SBI_CyberFraud_Statement.csv).
// Loaded as a real File object so it runs through the exact same ingest path as
// a manual upload: Web Crypto SHA-256, header detection, IST normalisation.
const SAMPLE_SBI_CSV = `Txn Date,UTR Number,Narration,Amount (INR),Type,Bank Name
2026-09-08 10:30:15,420192830110,UPI/CR/420192830110/SALARY CREDIT/TECHCORP,525000.00,CREDIT,State Bank of India
2026-09-08 10:31:04,420192830192,UPI/DR/420192830192/EXCHANGE ESCROW/WAZIRX-HOT,470000.00,DEBIT,State Bank of India
2026-09-08 10:31:22,420192830205,IMPS/DR/420192830205/MULE-SPLIT-01/HDFC00012,15000.00,DEBIT,State Bank of India
2026-09-08 10:31:39,420192830218,IMPS/DR/420192830218/MULE-SPLIT-02/ICIC00045,10000.00,DEBIT,State Bank of India
2026-09-08 10:31:51,420192830231,UPI/DR/420192830231/P2P-LIQUIDITY/BINANCE-P2P,5000.00,DEBIT,State Bank of India
`

export default function InvestigatePage() {
  const params = useParams()
  const caseId = params.caseId
  const { isDemoMode } = useDemoMode()
  const graphRef = useRef(null)
  const dossierFrameRef = useRef(null)
  const [nodes, setNodes] = useState([])
  const [edges, setEdges] = useState([])
  const [audit, setAudit] = useState([])
  const [chainOk, setChainOk] = useState(false)
  const [selected, setSelected] = useState(null)
  const [risk, setRisk] = useState(null)
  const [dilution, setDilution] = useState(null)
  // Offline dossier: shown in an in-page viewer because a popup opened from an
  // async handler is blocked by default in Chrome, which made the Export button
  // look dead on stage.
  const [dossier, setDossier] = useState(null)
  const [filter, setFilter] = useState(null)
  // Bumped whenever the chain grows, so the ledger component re-reads and
  // re-verifies the new entry instead of showing a stale two-entry chain.
  const [ledgerTick, setLedgerTick] = useState(0)
  const { hash, mapped, ingest } = useFileIngest()
  const activeWallet = selected || caseId

  async function loadHops(walletId = caseId) {
    try {
      const d = await fetchWalletHops(walletId)
      if (d.nodes?.length) {
        setNodes(d.nodes)
        setEdges(d.edges || [])
        return d
      }
    } catch (e) {
      // fall through to the case graph below
    }
    // Case IDs are not wallet addresses; hydrate the workspace from the case graph.
    const graph = await api(`/api/v1/cases/${caseId}/graph`)
    setNodes(graph.nodes || [])
    setEdges(graph.edges || [])
    return graph
  }

  useEffect(() => {
    loadHops(caseId).catch(() => toast.error('Hops load failed'))
    refreshChain().catch(() => {})
  }, [caseId])

  // One read path for the ledger: the inspector's evidence count and the chain
  // badge must agree after an ingest appends an entry.
  async function refreshChain() {
    const d = await fetchCaseAuditTrail(caseId)
    const entries = d.entries || []
    setAudit(entries)
    setChainOk(Boolean(entries.length) && (await verifyChain(entries)).ok)
    setLedgerTick(t => t + 1)
    return entries
  }

  useEffect(() => {
    if (!selected) return
    fetchWalletRisk(selected).then(setRisk).catch(()=>{})
  }, [selected])

  async function runDilution() {
    const res = await calculateDilution({ initial_taint_ratio: 0.5, hops: [{ wallet_address: activeWallet, pre_balance: 1000, received_amount: 500 }] })
    setDilution(res)
  }

  // Release the blob URL whenever the viewer closes or is replaced, and stop the
  // page behind the modal from scrolling (the workspace is wider than a phone).
  useEffect(() => {
    if (!dossier) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = e => { if (e.key === 'Escape') setDossier(null) }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
      if (dossier.url) URL.revokeObjectURL(dossier.url)
    }
  }, [dossier])

  async function exportPdf() {
    try {
      await buildAndShowDossier()
    } catch (err) {
      toast.error(`Dossier export failed — ${String(err?.message || err).slice(0, 120)}`)
    }
  }

  function dossierRisk() {
    const first = nodes.find(n => n.id === selected) || nodes.reduce((best, n) => (Number(n.risk_score) || 0) > (Number(best?.risk_score) || 0) ? n : best, null)
    if (!first) return {}
    const live = risk && String(risk.wallet_address) === String(first.id) ? risk : null
    const score = live ? live.overall_score : first.risk_score
    if (score === undefined || score === null) return {}
    const label = live?.risk_level ? `${score}/100 (${live.risk_level})` : `${score}/100`
    const rules = live?.score_breakdown
      ? Object.entries(live.score_breakdown).map(([k, v]) => `+${v} ${String(k).replace(/_/g, ' ')}`).join(', ')
      : null
    return { 'Composite risk score': rules ? `${label} — ${rules}` : `${label} — node position on the loaded trail` }
  }

  async function buildAndShowDossier() {
    const cy = graphRef.current?.getCy ? graphRef.current.getCy() : null
    const base64 = graphRef.current?.getSnapshotBase64 ? graphRef.current.getSnapshotBase64() : (cy ? cy.png({ full: true, scale: 1.5 }).split(',')[1] : null)
    // Attribute the dossier to the selected node, else the highest-value wallet
    // in the loaded graph — never to the case id itself.
    const targetWallet = selected || nodes.find(n => /wallet/i.test(String(n.type || '')))?.id || null
    const { blob, filename, mode, html } = await exportBsaPdf({
      case_id: caseId,
      target_wallet: targetWallet,
      graph_snapshot_base64: base64,
      // Certify the score that was actually computed for the wallet this dossier
      // names — the inspector's own result where available, else that node's
      // published score — never a fixed 70/100 for every export.
      risk: dossierRisk(),
      dilution: dilution || undefined,
      files: mapped.slice(0, 10).map(r => ({ name: r.utr ? `UTR ${r.utr} (${r.bank_name || 'bank'})` : 'evidence', sha256: hash || '' })),
    })
    const url = URL.createObjectURL(blob)
    if (mode === 'client') {
      setDossier({ url, filename, html })
      toast.success('Court dossier ready — review below, then print or download')
      return
    }
    const a = document.createElement('a')
    a.href = url; a.download = filename; a.click()
    URL.revokeObjectURL(url)
    toast.success('Court dossier downloaded')
  }

  function closeDossier() {
    setDossier(null)
  }

  // Every ingest is a ledger event: the digest is sealed as an EVIDENCE_INGEST
  // entry, so "Immutable Logged" above the table is literally what happened and
  // the chain badge recounts the entry it now has to cover.
  async function ingestAndSeal(file) {
    const result = await ingest(file)
    const actor = sessionGet('qnetra_user_email') || 'officer'
    await appendEvidenceToLedger(caseId, {
      action: 'EVIDENCE_INGEST',
      actor,
      payload: JSON.stringify({
        case_id: caseId,
        filename: file.name,
        file_sha256: result.hash,
        rows_total: result.rows.length,
      }),
      meta: { filename: file.name, sha256: result.hash },
    })
    await refreshChain().catch(() => {})
    return result
  }

  async function loadSampleCsv() {
    const file = new File([SAMPLE_SBI_CSV], 'Demo_SBI_CyberFraud_Statement.csv', { type: 'text/csv' })
    try {
      const result = await ingestAndSeal(file)
      toast.success(`Sample loaded: ${result.mapped.length} rows • SHA-256 ${result.hash.slice(0, 12)}… • sealed in the ledger`)
    } catch {
      toast.error('Sample load failed')
    }
  }

  function handleFilter(f) {
    setFilter(f)
  }

  // The filter bar is a real control: a filtered view of the graph keeps only
  // the matching nodes and the hops that actually connect them.
  const view = useMemo(() => {
    if (!filter) return { nodes, edges, active: false }
    const q = String(filter.query || '').trim().toLowerCase()
    const min = String(filter.minAmt ?? '').trim() === '' ? null : Number(filter.minAmt)
    const max = String(filter.maxAmt ?? '').trim() === '' ? null : Number(filter.maxAmt)
    const tier = filter.risk || 'ALL'
    const kept = nodes.filter(n => {
      const text = `${n.id} ${n.label || ''} ${n.type || ''}`.toLowerCase()
      if (q && !text.includes(q)) return false
      const score = Number(n.risk_score || 0)
      if (tier === 'CRITICAL' && score < 70) return false
      if (tier === 'HIGH' && score < 45) return false
      return true
    })
    const ids = new Set(kept.map(n => n.id))
    // Keep one hop of context around a name match, so searching "Mixer" still
    // shows the transfer that fed it instead of an orphan node.
    if (q) {
      edges.forEach(e => {
        if (ids.has(e.source)) ids.add(e.target)
        if (ids.has(e.target)) ids.add(e.source)
      })
    }
    const keptNodes = nodes.filter(n => ids.has(n.id))
    const keptEdges = edges.filter(e => {
      if (!ids.has(e.source) || !ids.has(e.target)) return false
      const amount = Number(e.amount)
      if (Number.isFinite(amount)) {
        if (min !== null && amount < min) return false
        if (max !== null && amount > max) return false
      }
      return true
    })
    return { nodes: keptNodes, edges: keptEdges, active: true }
  }, [nodes, edges, filter])

  // Tainted INR still crossing the trail, from the same recurrence the edge
  // labels use — the inspector never quotes a number the graph does not compute.
  const taintedInr = useMemo(() => Math.round(taintedByAsset(view.nodes, view.edges, 'INR')), [view.nodes, view.edges])

  return (
    <div className="h-full min-h-0 flex flex-col">
      <div className="p-3 border-b border-edge flex gap-2 items-center flex-wrap min-w-0">
        <h1 className="text-lg font-bold text-cyan truncate min-w-0">Investigation: {caseId}</h1>
        <button onClick={exportPdf} className="px-3 py-1 bg-panel border border-edge rounded text-sm">Sec 63(4) BSA Dossier — Open / Print</button>
        <SearchFilterBar onFilter={handleFilter} />
        {filter && (
          <span className="text-[11px] text-slate-400">
            Filtered: {view.nodes.length}/{nodes.length} nodes · {view.edges.length}/{edges.length} hops
            <button onClick={() => setFilter(null)} className="ml-2 text-cyan underline">Reset</button>
          </span>
        )}
      </div>
      <div className="flex-1 grid grid-cols-12 min-h-0 overflow-hidden">
        <aside className="col-span-3 min-w-0 border-r border-edge p-3 overflow-y-auto overflow-x-hidden min-h-0 space-y-4">
          <Narrator screen="investigate" />
          <div>
            <label className="flex items-center justify-center gap-2 w-full px-2 py-1.5 text-[11px] border border-dashed border-edge rounded cursor-pointer text-slate-300 hover:border-cyan hover:text-cyan">
              Attach bank statement (CSV)
              <input type="file" accept=".csv" onChange={async e => { const f = e.target.files?.[0]; if (!f) return; try { await ingestAndSeal(f); toast.success('Statement hashed and sealed in the ledger') } catch { toast.error('Ingest failed') } }} className="hidden" />
            </label>
            <button
              onClick={loadSampleCsv}
              className="mt-2 w-full px-2 py-1 text-[11px] border border-cyan/50 text-cyan rounded hover:bg-cyan/10"
              title="Hash a realistic SBI cyber-fraud statement with Web Crypto and load it into the graph"
            >
              Load Sample SBI Fraud CSV (Demo)
            </button>
            {hash && <div className="text-[10px] text-emerald-400 mt-1">[✓] Hash Generated & Immutable Logged: {hash.slice(0,12)}...</div>}
            {mapped.length > 0 && (
              <div className="mt-2 max-h-32 overflow-auto text-[10px] [&_td]:whitespace-nowrap [&_td]:pr-2">
                <table className="w-full">
                  <thead><tr><th>UTR</th><th>Amount</th><th>Time</th><th>Bank</th></tr></thead>
                  <tbody>
                    {mapped.slice(0,5).map((r,i) => <tr key={i}><td>{r.utr}</td><td>₹{Number(String(r.amount).replace(/[^\d.]/g, '') || 0).toLocaleString('en-IN')}</td><td>{r.timestamp}</td><td>{r.bank_name}</td></tr>)}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          <AuditTrailTable key={ledgerTick} caseId={caseId} />
        </aside>
        <main className="col-span-6 relative min-w-0 min-h-0 overflow-hidden">
          <GraphCanvas ref={graphRef} nodes={view.nodes} edges={view.edges} onNodeSelect={setSelected} />
        </main>
        <aside className="col-span-3 min-w-0 border-l border-edge p-3 overflow-y-auto overflow-x-hidden min-h-0 space-y-4">
          <div>
            <h2 className="text-sm font-bold text-cyan mb-1">Risk Inspector</h2>
            <RiskInspectorDrawer
              walletId={selected}
              nodeType={nodes.find(n => n.id === selected)?.type}
              caseId={caseId}
              taintedExposure={taintedInr}
              evidenceCount={audit.length + (mapped.length ? 1 : 0)}
              chainOk={chainOk}
            />
          </div>
          <div>
            <h2 className="text-sm font-bold text-cyan mb-1">Proportional Dilution — Sec 106 BNSS</h2>
            <DilutionCalculator />
          </div>
          <TimelineOrgan edges={view.edges} onNodeSelect={setSelected} />
          <AssistiveCoPilot caseId={caseId} />
        </aside>
      </div>

      {dossier && (
        <div className="fixed inset-0 z-50 bg-black/80 flex flex-col p-4" role="dialog" aria-modal="true" aria-label="Section 63(4) BSA dossier preview">
          <div className="flex items-center gap-2 flex-wrap mb-2">
            <span className="text-sm font-bold text-cyan min-w-0 truncate">Sec 63(4) BSA dossier — {caseId}</span>
            <span className="text-[11px] text-slate-400">Part A (IO) · Part B (examiner) · SHA-256 table · dilution math</span>
            <div className="ml-auto flex gap-2">
              <button onClick={() => { const w = dossierFrameRef.current?.contentWindow; if (w) { w.focus(); w.print() } }} className="px-3 py-1 bg-cyan text-black rounded text-xs font-semibold">Print / Save as PDF</button>
              <a href={dossier.url} download={dossier.filename} className="px-3 py-1 bg-panel border border-edge rounded text-xs">Download</a>
              <button onClick={closeDossier} className="px-3 py-1 bg-critical text-white rounded text-xs">Close</button>
            </div>
          </div>
          <iframe ref={dossierFrameRef} srcDoc={dossier.html} title="Sec 63(4) dossier" className="flex-1 w-full bg-white rounded border border-edge" />
        </div>
      )}
    </div>
  )
}
