'use client'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { fetchAgentAnalysis } from '../../lib/api'

const DISCLAIMER =
  'This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.'

// Reads the loaded trail. Every sentence is a count or a sum over the nodes the
// officer can see, so the summary cannot claim a mixer for a case that has none.
/**
 * @typedef {{ type?: string, verification_status?: string }} GraphNode
 * @typedef {{ asset?: string, amount?: number | string }} GraphEdge
 */

/** @param {GraphNode[]} [nodes] @param {GraphEdge[]} [edges] */
function summarise(nodes = [], edges = []) {
  if (!nodes.length) return null
  /** @type {Record<string, number>} */
  const byType = {}
  nodes.forEach(n => {
    const key = String(n.type || 'entity').toLowerCase()
    byType[key] = (byType[key] || 0) + 1
  })
  const inr = edges.filter(e => e.asset === 'INR').reduce((sum, e) => sum + (Number(e.amount) || 0), 0)
  const usdt = edges.filter(e => e.asset !== 'INR').reduce((sum, e) => sum + (Number(e.amount) || 0), 0)
  const confirmed = nodes.filter(n => n.verification_status === 'confirmed').length
  const parts = [
    `${nodes.length} entities and ${edges.length} edges are loaded.`,
    inr > 0 ? `INR moved: ₹${Math.round(inr).toLocaleString('en-IN')}.` : '',
    usdt > 0 ? `Crypto moved: ${Math.round(usdt).toLocaleString('en-IN')} USDT.` : '',
    byType.mixer ? `${byType.mixer} mixer node(s) present.` : 'No mixer node in this trail.',
    byType.bridge ? `${byType.bridge} bridge node(s) present.` : 'No cross-chain bridge in this trail.',
    byType.exchange ? `${byType.exchange} exchange/VASP node(s) present.` : 'No exchange node in this trail.',
    `${confirmed} of ${nodes.length} entities are confirmed by a stored exhibit; the rest are alleged.`,
  ]
  return { en: parts.filter(Boolean).join(' ') }
}

/** @param {{ caseId: string, nodes?: GraphNode[], edges?: GraphEdge[] }} props */
export default function AssistiveCoPilot({ caseId, nodes = [], edges = [] }) {
  const [lang, setLang] = useState('en')
  const [agent, setAgent] = useState(/** @type {Record<string, any> | null} */ (null))
  const [agentError, setAgentError] = useState('')
  const [agentLoading, setAgentLoading] = useState(false)

  // Ask the server for the deterministic pre-analysis of this case. The panel
  // shows only what the server returned; a failure is shown, never filled in.
  async function loadAgent() {
    if (!caseId) return
    setAgentLoading(true)
    setAgentError('')
    try {
      setAgent(await fetchAgentAnalysis(caseId))
    } catch (err) {
      setAgent(null)
      setAgentError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setAgentLoading(false)
    }
  }

  useEffect(() => {
    loadAgent()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caseId])
  const summary = summarise(nodes, edges)
  const summaryEn = summary ? summary.en : 'No graph is loaded yet, so there is nothing to summarise.'
  // The Hindi panel is a translation of the same figures; when there is no graph
  // it says so rather than describing a trail that is not on screen.
  const summaryHi = summary
    ? `इस केस में ${nodes.length} इकाइयाँ और ${edges.length} लेन-देन लोड हैं। ऊपर दिए गए आंकड़े ग्राफ़ से लिए गए हैं।`
    : 'अभी कोई ग्राफ़ लोड नहीं है, इसलिए सारांश उपलब्ध नहीं है।'

  const notice = `NOTICE UNDER SECTION 168 READ WITH SECTION 94 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA (BNSS), 2023
(Immediate bank lien / hold on proceeds of crime)

Case ID: ${caseId}
To: Nodal / Compliance Officer, Bank & FIU-IND reporting VASP
Subject: Production of KYC records and lien hold on tainted proceeds

1. Whereas an investigation is in progress into an offence of cyber-enabled financial fraud, you are hereby directed under Section 94 BNSS 2023, read with the emergency production powers under Section 168 BNSS 2023, to:
   (a) produce complete KYC, onboarding, device and IP logs for the accounts, UPI handles and wallet addresses listed in the case annexure;
   (b) place an immediate lien / hold on the identified proceeds of crime;
   (c) preserve the transaction chain and confirm the hold in writing to the undersigned within the stipulated SLA.

2. Proportional dilution safeguard (analytical estimate under Section 94 BNSS 2023):
   The hold is limited to the tainted proportion of the balance computed by the proportional dilution method in the case annexure (per-hop decay of the taint ratio). Innocent customer balances, commingled exchange liquidity pools and third-party funds that are not traceable to the proceeds of crime shall NOT be frozen. A release of the untainted balance shall be processed by the intermediary on receipt of written intimation from the Investigating Officer.

3. Restoration of property is sought under Section 107 BNSS 2023; the affected person may apply for release of the untainted portion before the competent court.

4. This notice is issued in the public interest and must be acted upon within the Golden Hour wherever the transaction trail is still within the lien window.

Place: Cyber Cell, Chandigarh
Date: ${new Date().toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })}
Issuing Authority: Investigating Officer, Cyber Cell (DSC to be affixed)

${DISCLAIMER}`

  async function copyNotice() {
    // A blocking alert() on stage is a dead end if the clipboard is denied;
    // report through the app's toast system and leave Download as the fallback.
    try {
      await navigator.clipboard.writeText(notice)
      toast.success('Freeze notice copied to clipboard')
    } catch {
      toast.error('Clipboard blocked by the browser — use Download .txt Notice')
    }
  }
  function downloadNotice() {
    const blob = new Blob([notice], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${caseId}_bnss_notice.txt`; a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-3 text-xs">
      <div className="flex gap-2">
        <button onClick={() => setLang('en')} className={`px-2 py-1 rounded ${lang==='en' ? 'bg-cyan text-black' : 'border border-edge'}`}>EN</button>
        <button onClick={() => setLang('hi')} className={`px-2 py-1 rounded ${lang==='hi' ? 'bg-cyan text-black' : 'border border-edge'}`}>हिंदी</button>
      </div>
      <div className="border border-edge rounded p-2 space-y-1">
        <div className="flex items-center justify-between gap-2">
          <span className="font-bold text-cyan">Pre-analysis for expert review</span>
          <span className="text-slate-400">{agent?.engine || 'deterministic rules'}</span>
        </div>
        {agentLoading && <div className="text-slate-400">Analysing the stored graph…</div>}
        {agentError && (
          <div role="alert" className="text-red-300">
            Pre-analysis failed: {agentError}{' '}
            <button type="button" onClick={loadAgent} className="ml-1 underline text-red-200">Retry</button>
          </div>
        )}
        {agent && (
          <div className="space-y-1 text-slate-300">
            <div>
              Risk <span className="font-mono text-cyan">{agent.risk_score}/100</span> ({agent.risk_tier}) · choke point{' '}
              <span className="font-mono">{agent.choke_point || 'none'}</span>
            </div>
            <ul className="list-disc pl-4 space-y-0.5">
              {(agent.patterns || []).length === 0 && <li>No pattern rule fired on this graph.</li>}
              {(agent.patterns || []).slice(0, 5).map((/** @type {any} */ p, /** @type {number} */ i) => (
                <li key={`${p.rule}-${i}`} className="break-words"><span className="text-slate-200">{p.title}</span> — {p.description}</li>
              ))}
            </ul>
            <div className="break-words">
              Cross-case overlaps: {(agent.correlations || []).length === 0
                ? 'none with a case you can read'
                : (agent.correlations || []).map((/** @type {any} */ c) => `${c.other_case} (${(c.shared_nodes || []).join(', ')})`).join('; ')}
            </div>
            <div className="text-cyan">Suggested action: {agent.suggested_action}</div>
            <div className="text-slate-500">Engine: {agent.engine} · model used: {agent.ai_used ? 'yes' : 'no'}</div>
          </div>
        )}
      </div>
      <div className="text-slate-300 leading-relaxed">{lang === 'en' ? summaryEn : summaryHi}</div>
      <div className="text-xs text-slate-400">
        Generated from the entities and edges currently loaded. Count it, then check it against the graph before quoting it in a notice.
      </div>
      <div className="border border-edge rounded p-2 text-xs text-slate-400 space-y-1">
        <div className="font-bold text-cyan">Statutory basis — MHA / I4C CFCFRMS SOP</div>
        <div>• Section 94 BNSS, 2023 — production order to bank / VASP; immediate lien requested through CFCFRMS and the bank fraud desk.</div>
        <div>• Section 107 BNSS, 2023 — application to the Magistrate for attachment, forfeiture or restoration of property.</div>
        <div>• Section 106 BNSS, 2023 — police seizure of property, reported to the Magistrate under s.106(2)–(3).</div>
        <div>• Proportional dilution safeguard — freeze only the tainted proportion, never innocent exchange liquidity pools.</div>
      </div>
      <div className="flex gap-2">
        <button onClick={copyNotice} className="px-2 py-1 border border-edge rounded">Copy Notice</button>
        <button onClick={downloadNotice} className="px-2 py-1 border border-edge rounded">Download .txt Notice</button>
      </div>
      <div className="text-xs text-slate-400 border-t border-edge pt-2">
        Mandatory Statutory Notice: {DISCLAIMER} All actions must be reviewed by the Investigating Officer before dispatch.
      </div>
    </div>
  )
}
