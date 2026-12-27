'use client'
import { useEffect, useMemo, useRef, useState } from 'react'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { toast } from 'sonner'
import { useFileIngest } from '../../../../hooks/useFileIngest'
import { api, fetchWalletRisk, fetchGraphAnalytics, exportBsaPdf, fetchCaseAuditTrail, uploadForm } from '../../../../lib/api'
import GraphCanvas from '../../../../components/organs/GraphCanvas'
import Narrator from '../../../../components/Narrator'
import RiskInspectorDrawer from '../../../../components/organs/RiskInspectorDrawer'
import DilutionCalculator from '../../../../components/organs/DilutionCalculator'
import CorrelationPanel from '../../../../components/organs/CorrelationPanel'
import TimelineOrgan from '../../../../components/organs/TimelineOrgan'
import MoneyTrailPanel from '../../../../components/organs/MoneyTrailPanel'
import GraphIntelligence from '../../../../components/organs/GraphIntelligence'
import AuditTrailTable from '../../../../components/organs/AuditTrailTable'
import SearchFilterBar from '../../../../components/organs/SearchFilterBar'
import AssistiveCoPilot from '../../../../components/organs/AssistiveCoPilot'
import ErrorBanner from '../../../../components/ErrorBanner'
import Button from '../../../../components/ui/Button'
import Card from '../../../../components/ui/Card'
import Badge from '../../../../components/ui/Badge'
import Table from '../../../../components/ui/Table'
import { SAMPLE_SBI_CSV } from '../../../../lib/samples'
import { sessionGet } from '../../../../lib/session'
import { useNarrowScreen } from '../../../../lib/useNarrowScreen'

/**
 * @typedef {{ id: string, label?: string, type?: string, risk_score?: number, timestamp?: string }} GraphNodeItem
 * @typedef {{ id: string, source: string, target: string, amount?: number | string }} GraphEdgeItem
 * @typedef {{ expected_prev_hash?: string, prev_hash?: string, payload_sha256?: string, action?: string, actor_id?: string, role?: string, timestamp_utc?: string }} AuditEntryLite
 * @typedef {{ id?: string, filename?: string, sha256?: string, size_bytes?: number }} EvidenceLite
 * @typedef {{ filename: string, sha256: string, evidenceId?: string | null, verified: boolean }} SealInfo
 * @typedef {{ url: string, filename: string }} DossierInfo
 * @typedef {{ query: string, minAmt: string, maxAmt: string, risk: string, limit: number }} GraphFilter
 */

/**
 * Mobile-only summary row for a long list: shows the title and count, opens the
 * list on the first tap and closes it on a second tap. Hidden on desktop.
 * @param {{ label: string, children: import('react').ReactNode }} props
 */
function MobileFold({ label, children }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="border border-edge rounded">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(v => !v)}
        className="w-full min-h-[40px] px-3 py-2 flex items-center justify-between gap-2 text-left text-xs text-cyan"
      >
        <span className="font-bold">{label}</span>
        <span aria-hidden="true">{open ? '▾' : '▸'}</span>
      </button>
      {open && <div className="p-3 border-t border-edge">{children}</div>}
    </div>
  )
}

export default function InvestigatePage() {
  const params = useParams()
  // A route param can be a string or an array in the App Router types; this
  // screen only ever reads one case id.
  const caseId = String(Array.isArray(params.caseId) ? params.caseId[0] : params.caseId || '')
  // The rail's "Investigation Graph" link follows the case the officer is
  // actually reading, so it stops jumping back to the seeded jury case.
  useEffect(() => {
    if (!caseId) return
    try {
      localStorage.setItem('qnetra_active_case', String(caseId))
      setDemoSession(sessionGet('qnetra_demo_mode') === '1')
    } catch {}
  }, [caseId])
  const graphRef = useRef(/** @type {{ getSnapshotBase64: () => string | null, getCy: () => import('cytoscape').Core | null } | null} */ (null))
  const [nodes, setNodes] = useState(/** @type {GraphNodeItem[]} */ ([]))
  const [edges, setEdges] = useState(/** @type {GraphEdgeItem[]} */ ([]))
  const [audit, setAudit] = useState(/** @type {AuditEntryLite[]} */ ([]))
  const [evidence, setEvidence] = useState(/** @type {EvidenceLite[]} */ ([]))
  const [chain, setChain] = useState(/** @type {{ verified: boolean, first_bad_index?: number | null, legacy_rows?: number } | null} */ (null))
  const [chainLoading, setChainLoading] = useState(false)
  const [chainError, setChainError] = useState('')
  const [selected, setSelected] = useState(/** @type {string | null} */ (null))
  const [risk, setRisk] = useState(/** @type {Record<string, unknown> | null} */ (null))
  // loading | ready | notFound | error
  const [status, setStatus] = useState('loading')
  const [loadError, setLoadError] = useState('')
  const [dossier, setDossier] = useState(/** @type {DossierInfo | null} */ (null))
  const [dossierUrl, setDossierUrl] = useState('')
  const [filter, setFilter] = useState(/** @type {GraphFilter | null} */ (null))
  const [analytics, setAnalytics] = useState(/** @type {import('react').ComponentProps<typeof GraphIntelligence>['analytics']} */ (null))
  const [totals, setTotals] = useState(/** @type {Record<string, { amount?: number | string, decimals?: number | null }> | null} */ (null))
  // graph | money: the graph workspace stays the default view of a case.
  const [caseView, setCaseView] = useState('graph')
  const [demoSession, setDemoSession] = useState(/** @type {boolean | null} */ (null))
  const [ledgerTick, setLedgerTick] = useState(0)
  // What the server stored for the last upload: its digest, its evidence id and
  // whether the bytes match. The old screen printed a browser hash and called it
  // the ledger entry. This holds the server's answer instead.
  const [seal, setSeal] = useState(/** @type {SealInfo | null} */ (null))
  const [sealError, setSealError] = useState('')
  const [sealBusy, setSealBusy] = useState(false)
  const lastFile = useRef(/** @type {File | null} */ (null))
  const csvInputRef = useRef(/** @type {HTMLInputElement | null} */ (null))
  const { hash, mapped, ingest } = useFileIngest()
  // On a phone the canvas comes first and long lists collapse to summary rows.
  const narrow = useNarrowScreen()
  const activeWallet = selected

  async function loadCase() {
    setStatus('loading')
    setLoadError('')
    // A new case id reuses this component, so clear the previous case's
    // selection, risk, intelligence, ledger and seal before loading the new one.
    setSelected(null)
    setRisk(null)
    setAnalytics(null)
    setTotals(null)
    setCaseView('graph')
    setAudit([])
    setEvidence([])
    setChain(null)
    setSeal(null)
    setSealError('')
    setFilter(null)
    try {
      // A case id is not a wallet address: read the case graph directly instead of
      // asking the wallet endpoint first and treating its empty answer as success.
      // Graph intelligence is read in parallel, so the first analysis is ready
      // in one round trip; a failure there does not hide the graph.
      const [graph, intel] = await Promise.all([
        api(`/api/v1/cases/${caseId}/graph`),
        Promise.resolve(fetchGraphAnalytics(caseId)).catch(() => null),
      ])
      setNodes(graph.nodes || [])
      setEdges(graph.edges || [])
      setTotals(graph.totals || null)
      setAnalytics(intel && typeof intel === 'object' ? intel : null)
      setStatus((graph.nodes || []).length ? 'ready' : 'empty')
      const auto = intel?.choke_point?.node || (graph.nodes || [])[0]?.id
      if (auto) setSelected(prev => prev || auto)
    } catch (err) {
      const errObj = /** @type {{ status?: number, message?: string }} */ (err)
      const code = errObj.status
      setNodes([])
      setEdges([])
      if (code === 404) {
        setStatus('notFound')
        return
      }
      setLoadError(String(errObj.message || err).slice(0, 160))
      setStatus('error')
    }
  }

  // Re-read totals and graph intelligence after a money-trail record changes,
  // so the panel shows fresh server values without leaving its tab.
  async function refreshCaseIntel() {
    try {
      const [graph, intel] = await Promise.all([
        api(`/api/v1/cases/${caseId}/graph`),
        Promise.resolve(fetchGraphAnalytics(caseId)).catch(() => null),
      ])
      setTotals(graph?.totals || null)
      if (intel && typeof intel === 'object') setAnalytics(intel)
    } catch {
      // The trail already reloaded; keep the last server totals instead of blanking the tab.
    }
  }

  // One read path for the ledger: the inspector's evidence count and the chain
  // badge must agree after an ingest appends an entry. A failure is shown by the
  // ledger table instead of blanking the whole investigation screen.
  async function refreshChain() {
    setChainLoading(true)
    setChainError('')
    try {
      const d = await fetchCaseAuditTrail(caseId)
      const entries = d.entries || []
      setAudit(entries)
      setEvidence(d.evidence || [])
      // The server verdict includes the keyed chain and the anchor table.
      setChain(d.chain || null)
      setLedgerTick(t => t + 1)
      return d
    } catch (err) {
      setChainError(String(err instanceof Error ? err.message : err).slice(0, 160))
      return null
    } finally {
      setChainLoading(false)
    }
  }

  useEffect(() => {
    loadCase()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId])

  // The folded ledger is not mounted until it opens, so on a phone the page
  // reads the trail itself for the entry count and the chain verdict.
  useEffect(() => {
    if (narrow) refreshChain()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId, narrow])

  useEffect(() => {
    if (!selected) return
    fetchWalletRisk(selected).then(setRisk).catch(() => setRisk(null))
  }, [selected])

  // Release the blob URL whenever the viewer closes or is replaced, and stop the
  // page behind the modal from scrolling (the workspace is wider than a phone).
  useEffect(() => {
    if (!dossier) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    /** @param {KeyboardEvent} e */
    const onKey = e => { if (e.key === 'Escape') setDossier(null) }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
    }
  }, [dossier])

  useEffect(() => () => { if (dossierUrl) URL.revokeObjectURL(dossierUrl) }, [dossierUrl])

  async function exportPdf() {
    try {
      // P17-F01: the certificate carries only server-generated content; no
      // browser-rendered graph image is sent or embedded.
      const targetWallet = selected || nodes.find(n => /wallet/i.test(String(n.type || '')))?.id || null
      const { blob, filename } = await exportBsaPdf({
        case_id: caseId,
        target_wallet: targetWallet,
      })
      const url = URL.createObjectURL(blob)
      setDossierUrl(url)
      setDossier({ url, filename })
      toast.success('Dossier issued by the server — review, then print or download')
    } catch (err) {
      // No browser-made certificate: an unsigned lookalike is worse than an error.
      toast.error(`Dossier not issued — ${String(err instanceof Error ? err.message : err).slice(0, 140)}`)
    }
  }

  function closeDossier() {
    setDossier(null)
    if (dossierUrl) URL.revokeObjectURL(dossierUrl)
    setDossierUrl('')
  }

  // The server records EVIDENCE_UPLOAD in the hash chain when the file lands, so
  // the browser only has to re-read the chain instead of sealing its own entry.
  /** @param {File} file */
  async function ingestAndSeal(file) {
    setSealError('')
    const result = await ingest(file)
    const fd = new FormData()
    fd.append('file', file)
    fd.append('case_id', caseId)
    fd.append('client_sha256', result.hash)
    const stored = await uploadForm('/api/v1/ingest/batch', fd)
    const chain = await refreshChain()
    const evidenceRows = /** @type {EvidenceLite[]} */ (chain?.evidence || [])
    const row = evidenceRows.find(e => e.filename === file.name)
    // No browser-digest fallback: a response without the server digest shows
    // that fact instead of presenting the browser hash as custody.
    const serverSha = String(stored?.sha256 || '')
    setSeal({
      filename: file.name,
      sha256: serverSha,
      evidenceId: row?.id || null,
      verified: Boolean(serverSha && row && row.sha256 === serverSha),
    })
    return result
  }

  async function loadSampleCsv() {
    const file = new File([SAMPLE_SBI_CSV], 'Demo_SBI_CyberFraud_Statement.csv', { type: 'text/csv' })
    lastFile.current = file
    setSealBusy(true)
    try {
      const result = await ingestAndSeal(file)
      toast.success(`Sample uploaded to case ${caseId}: ${result.mapped.length} rows read`)
    } catch (err) {
      setSealError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setSealBusy(false)
    }
  }

  const view = useMemo(() => {
    if (!filter) return { nodes, edges, active: false }
    const q = String(filter.query || '').trim().toLowerCase()
    const min = String(filter.minAmt ?? '').trim() === '' ? null : Number(filter.minAmt)
    const max = String(filter.maxAmt ?? '').trim() === '' ? null : Number(filter.maxAmt)
    const tier = filter.risk || 'ALL'
    const kept = nodes.filter(n => {
      const text = `${n.id} ${n.label || ''} ${n.type || ''}`.toLowerCase()
      if (q && !text.includes(q)) return false
      // A tier filter only applies to nodes the server actually scored; an
      // unscored node is not treated as zero and is not given a tier.
      if (tier !== 'ALL') {
        if (typeof n.risk_score !== 'number') return false
        if (tier === 'CRITICAL' && n.risk_score < 70) return false
        if (tier === 'HIGH' && n.risk_score < 45) return false
      }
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
    const edgesWithId = keptEdges.map(e => ({ ...e, id: e.id || `${e.source}-${e.target}` }))
    return { nodes: keptNodes, edges: edgesWithId, active: true }
  }, [nodes, edges, filter])
  // Same count TimelineOrgan builds: every edge plus every node that has a time.
  const timelineCount = view.edges.length + view.nodes.filter(n => n && n.timestamp).length

  if (status === 'loading') {
    return <div className="p-6 text-sm text-slate-400">Loading case {caseId}…</div>
  }

  if (status === 'notFound') {
    return (
      <div className="p-6 space-y-3">
        <h1 className="text-lg font-bold text-cyan">Case {caseId} not found</h1>
        <p className="text-sm text-slate-400">This case id is not on the server. Check the case number, or pick a case from the queue.</p>
        <Link href="/officer/dashboard" className="inline-block px-3 py-1.5 bg-cyan text-black rounded text-sm font-semibold">Back to case queue</Link>
      </div>
    )
  }

  if (status === 'empty') {
    return (
      <div className="p-6 space-y-3">
        <h1 className="text-lg font-bold text-cyan">Case {caseId} has no graph</h1>
        <p className="text-sm text-slate-400">The case is on the server but holds no entities or edges yet. Attach a statement or open another case.</p>
        <Link href="/officer/dashboard" className="inline-block px-3 py-1.5 border border-edge rounded text-sm">Back to case queue</Link>
      </div>
    )
  }

  if (status === 'error') {
    return (
      <div className="p-6 space-y-3">
        <h1 className="text-lg font-bold text-cyan">Case {caseId} could not be loaded</h1>
        <ErrorBanner title="The server did not return this case" message={loadError} onRetry={loadCase} />
        <Link href="/officer/dashboard" className="inline-block px-3 py-1.5 border border-edge rounded text-sm">Back to case queue</Link>
      </div>
    )
  }

  return (
    <div className="h-full min-h-0 w-full flex flex-col overflow-x-hidden">
      <div className="p-3 border-b border-edge flex gap-2 items-center flex-wrap min-w-0">
        <h1 className="text-lg font-bold text-cyan truncate min-w-0">Investigation: {caseId}</h1>
        <div className="flex gap-1" role="tablist" aria-label="Case view">
          <button
            type="button"
            role="tab"
            aria-selected={caseView === 'graph'}
            onClick={() => setCaseView('graph')}
            className={`px-2 py-1 border rounded text-xs ${caseView === 'graph' ? 'border-cyan text-cyan bg-cyan/10' : 'border-edge text-slate-300'}`}
          >
            Graph
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={caseView === 'money'}
            onClick={() => setCaseView('money')}
            className={`px-2 py-1 border rounded text-xs ${caseView === 'money' ? 'border-cyan text-cyan bg-cyan/10' : 'border-edge text-slate-300'}`}
          >
            Money trail
          </button>
        </div>
        <button onClick={exportPdf} className="px-3 py-1 bg-panel border border-edge rounded text-sm">Sec 63(4) BSA Dossier — Issue from server</button>
        <SearchFilterBar onFilter={setFilter} />
        {filter && (
          <span className="text-xs text-slate-400">
            Filtered: {view.nodes.length}/{nodes.length} nodes · {view.edges.length}/{edges.length} edges
            <button onClick={() => setFilter(null)} className="ml-2 text-cyan underline">Reset</button>
          </span>
        )}
      </div>
      {/* At 390 px these three columns must stack: the canvas needs a real height
          and the inspector needs its own, so neither collapses to a few pixels. */}
      {caseView === 'money' ? (
        <div className="flex-1 min-h-0 overflow-y-auto p-3">
          <MoneyTrailPanel caseId={caseId} totals={totals} analytics={analytics} nodes={nodes} onCaseChanged={refreshCaseIntel} />
        </div>
      ) : (
      <div className="flex-1 flex flex-col lg:grid lg:grid-cols-12 min-h-0 overflow-y-auto lg:overflow-hidden">
        <aside className="order-2 lg:order-none lg:col-span-3 min-w-0 shrink-0 border-b lg:border-b-0 lg:border-r border-edge p-3 lg:overflow-y-auto overflow-x-hidden lg:min-h-0 space-y-4">
          <Narrator screen="investigate" />
          <Card title="Attach evidence">
            <Button variant="secondary" className="w-full" disabled={sealBusy} onClick={() => csvInputRef.current?.click()}>
              Attach bank statement (CSV)
            </Button>
            <input ref={csvInputRef} id="evidence-csv-input" aria-label="Attach bank statement CSV"
              type="file"
              accept=".csv"
              tabIndex={-1}
              className="sr-only"
              aria-hidden="true"
              onChange={async e => {
                const f = e.target.files?.[0]
                e.target.value = ''
                if (!f) return
                lastFile.current = f
                setSealBusy(true)
                setSealError('')
                try { await ingestAndSeal(f); toast.success(`Statement uploaded to case ${caseId}`) } catch (err) { setSealError(String(err instanceof Error ? err.message : err).slice(0, 160)) } finally { setSealBusy(false) }
              }}
            />
            {demoSession === false && (
              <button
                onClick={loadSampleCsv}
                disabled={sealBusy}
                className="mt-2 w-full px-2 py-1 text-xs border border-cyan/50 text-cyan rounded hover:bg-cyan/10 disabled:opacity-60"
                title="Upload a sample SBI cyber-fraud statement to this case"
              >
                {sealBusy ? 'Uploading…' : 'Load Sample SBI Fraud CSV (Demo)'}
              </button>
            )}
            {seal && (
              <div className="mt-2 text-xs border border-edge rounded p-2 space-y-0.5">
                <div className="text-slate-400">Server digest</div>
                <div className="font-mono text-emerald-300 break-all">{seal.sha256 || 'not returned by the server'}</div>
                <div className="text-slate-400">Evidence id: <span className="font-mono text-slate-200">{seal.evidenceId || 'not returned by the server'}</span></div>
                <div className={seal.verified ? 'text-emerald-400' : 'text-amber-300'}>
                  {seal.verified ? 'Stored bytes match the recorded digest' : 'Stored bytes could not be matched to the chain row'}
                </div>
              </div>
            )}
            {sealError && (
              <div className="mt-2">
                <ErrorBanner
                  title="Upload failed"
                  message={sealError}
                  retrying={sealBusy}
                  onRetry={async () => { if (!lastFile.current) return; setSealBusy(true); try { await ingestAndSeal(lastFile.current) } catch (err) { setSealError(String(err instanceof Error ? err.message : err).slice(0, 160)) } finally { setSealBusy(false) } }}
                />
              </div>
            )}
            {mapped.length > 0 && (
              <div className="mt-2 max-h-32 overflow-auto text-xs [&_td]:whitespace-nowrap [&_td]:pr-2">
                <table className="w-full">
                  <thead><tr><th>UTR</th><th>Amount</th><th>Time</th><th>Bank</th></tr></thead>
                  <tbody>
                    {mapped.slice(0,5).map((r,i) => <tr key={i}><td>{r.utr}</td><td>₹{Number(String(r.amount).replace(/[^\d.]/g, '') || 0).toLocaleString('en-IN')}</td><td>{r.timestamp}</td><td>{r.bank_name}</td></tr>)}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
          {/* One trail read per case view: the table renders the entries this page
              already fetched instead of asking the server a second time. */}
          {narrow ? (
            <MobileFold label={`Audit ledger, ${audit.length} ${audit.length === 1 ? 'entry' : 'entries'}`}>
              <AuditTrailTable caseId={caseId} entries={audit} evidence={evidence} loading={chainLoading} error={chainError} onRefresh={refreshChain} chain={chain} />
            </MobileFold>
          ) : (
            <AuditTrailTable caseId={caseId} entries={audit} evidence={evidence} loading={chainLoading} error={chainError} onRefresh={refreshChain} chain={chain} />
          )}
        </aside>
        <main className="order-1 lg:order-none lg:col-span-6 relative min-w-0 min-h-[360px] lg:min-h-0 overflow-hidden">
          <GraphCanvas ref={graphRef} nodes={view.nodes} edges={view.edges} onNodeSelect={setSelected} selectedId={selected} />
        </main>
        <aside className="order-3 lg:order-none lg:col-span-3 min-w-0 border-t lg:border-t-0 lg:border-l border-edge p-3 overflow-y-auto overflow-x-hidden min-h-[320px] space-y-4">
          <Card title="Graph Intelligence">
            <GraphIntelligence analytics={analytics} />
          </Card>
          <Card title="Risk Inspector">
            <RiskInspectorDrawer
              walletId={selected}
              node={nodes.find(n => n.id === selected) || null}
              caseId={caseId}
              evidenceCount={evidence.length}
              chainOk={Boolean(chain?.verified)}
            />
          </Card>
          <Card title="Proportional Dilution — working estimate">
            <DilutionCalculator caseId={caseId} />
          </Card>
          <Card title="P2P / Fiat-Crypto Correlation (hypothesis only)">
            <CorrelationPanel caseId={caseId} />
          </Card>
          {narrow ? (
            <MobileFold label={`Timeline, ${timelineCount} ${timelineCount === 1 ? 'event' : 'events'}`}>
              <TimelineOrgan edges={view.edges} nodes={view.nodes} onNodeSelect={setSelected} />
            </MobileFold>
          ) : (
            <TimelineOrgan edges={view.edges} nodes={view.nodes} onNodeSelect={setSelected} />
          )}
          <AssistiveCoPilot caseId={caseId} nodes={view.nodes} edges={view.edges} />
        </aside>
      </div>
      )}

      {dossier && (
        <div className="fixed inset-0 z-50 bg-black/80 flex flex-col p-4" role="dialog" aria-modal="true" aria-label="Section 63(4) BSA dossier preview">
          <div className="flex items-center gap-2 flex-wrap mb-2">
            <span className="text-sm font-bold text-cyan min-w-0 truncate">Sec 63(4) BSA dossier — {caseId}</span>
            <span className="text-xs text-slate-400">Part A (IO) · Part B (examiner) · SHA-256 re-verified from stored evidence</span>
            <div className="ml-auto flex gap-2">
              <a href={dossier.url} download={dossier.filename} className="px-3 py-1 bg-panel border border-edge rounded text-xs">Download PDF</a>
              <button onClick={closeDossier} className="px-3 py-1 bg-critical text-white rounded text-xs">Close</button>
            </div>
          </div>
          <iframe src={dossier.url} title="Sec 63(4) dossier" className="flex-1 w-full bg-white rounded border border-edge" />
        </div>
      )}
    </div>
  )
}
