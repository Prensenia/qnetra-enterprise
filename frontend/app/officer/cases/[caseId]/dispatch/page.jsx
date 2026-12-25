'use client'
import { useEffect, useState } from 'react'
import { api, fetchCaseAuditTrail, isBackendUnreachable } from '../../../../../lib/api'
import { lookupBank } from '../../../../../lib/bankHelplines'
import { sessionGet } from '../../../../../lib/session'
import { restorationPacketFilename } from '../../../../../lib/restoration'
import { useParams } from 'next/navigation'
import { toast } from 'sonner'
import Narrator from '../../../../../components/Narrator'

// Which institution a node belongs to, read from the case graph. The screen used
// to name HDFC, ICICI and CoinDCX for every case, including SBI-WazirX cases.
/**
 * @typedef {{ type?: string, label?: string, id?: string, metadata?: { bank?: string, exchange?: string, lea_email?: string, fiu_status?: string } }} GraphNode
 * @typedef {{ name: string, kind: string, contact: string, status?: string }} Addressee
 * @typedef {{ id?: string, filename?: string, sha256?: string, size_bytes?: number }} EvidenceItem
 * @typedef {{ nodes?: GraphNode[], edges?: unknown[] }} CaseGraph
 */

/** @param {GraphNode[]} [nodes] @returns {Addressee[]} */
function addressees(nodes = []) {
  /** @type {Addressee[]} */
  const rows = []
  /** @type {Set<string>} */
  const seen = new Set()
  for (const node of nodes) {
    const type = String(node.type || '').toLowerCase()
    const label = String(node.label || node.id || '')
    if (/bank|upi/.test(type)) {
      const bank = lookupBank(node?.metadata?.bank || label)
      const name = bank?.name || node?.metadata?.bank || label
      if (!name || seen.has(name)) continue
      seen.add(name)
      rows.push({
        name,
        kind: 'Bank',
        contact: bank ? bank.numbers.join(' / ') : 'branch / nodal contact not in the bundled helpline list',
      })
    } else if (/vasp|exchange/.test(type)) {
      const meta = node.metadata || {}
      const name = meta.exchange || label
      if (!name || seen.has(name)) continue
      seen.add(name)
      rows.push({
        name,
        kind: 'VASP',
        contact: meta.lea_email || 'compliance contact not returned by the directory',
        status: meta.fiu_status,
      })
    }
  }
  return rows
}

/** @param {string} caseId @param {Addressee[]} rows @returns {string} */
function restorationPacket(caseId, rows) {
  return `APPLICATION FOR RESTORATION OF PROPERTY
Section 107, Bharatiya Nagarik Suraksha Sanhita, 2023

Case ID: ${caseId}
Date: ${new Date().toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })}

To: The Competent Court / The Investigating Officer

1. The applicant is the complainant in case ${caseId}, registered on the Q-Netra
   cyber-fraud intake.
2. Funds identified as proceeds of crime have been placed on lien with:
${rows.length ? rows.map(r => `   - ${r.name} (${r.kind})`).join('\n') : '   - no institution has been resolved for this case yet'}
3. The applicant seeks restoration of the untainted balance under Section 107
   BNSS 2023, limited to the amount that the proportional dilution calculation
   does not attribute to the proceeds of crime.
4. The applicant undertakes to file an indemnity bond and to produce the NCRP
   acknowledgement and bank statement on the next date of hearing.

This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.`
}

export default function DispatchPage() {
  const params = useParams()
  const caseId = String(params.caseId)
  const [caseData, setCaseData] = useState(/** @type {CaseGraph | null} */ (null))
  const [evidence, setEvidence] = useState(/** @type {EvidenceItem[]} */ ([]))
  const [loadError, setLoadError] = useState('')
  const [msg, setMsg] = useState('')
  // Only a notice that came back from the server may be labelled as served;
  // the local draft shown after an unreachable backend is not a server notice.
  const [noticeFromServer, setNoticeFromServer] = useState(false)
  const [role, setRole] = useState(/** @type {string | null} */ (null))
  useEffect(() => {
    try { setRole(sessionGet('qnetra_role')) } catch {}
  }, [])
  // The API login stores "Auditor"; the demo login stores "Compliance Auditor".
  // Match either so read-only mode can never be bypassed by the shorter string.
  const isAuditor = /auditor/i.test(role || '')

  useEffect(() => {
    if (!caseId) return
    api(`/api/v1/cases/${caseId}/graph`)
      .then(setCaseData)
      .catch(err => {
        setCaseData(null)
        setLoadError(String(err instanceof Error ? err.message : err).slice(0, 140))
      })
    fetchCaseAuditTrail(caseId)
      .then(d => setEvidence(d.evidence || []))
      .catch(() => setEvidence([]))
  }, [caseId])

  const rows = addressees(caseData?.nodes || [])
  const canDispatch = rows.length > 0

  function buildNotice() {
    const to = rows.map(r => `${r.name}${r.contact ? ` (${r.contact})` : ''}`).join('; ')
    return `FREEZE / LIEN NOTICE — ${caseId}

To: ${to}

Sir / Madam,

Under Section 94 of the Bharatiya Nagarik Suraksha Sanhita, 2023, you are directed to produce the records of the accounts and wallet addresses identified in the annexed trail of case ${caseId}, to preserve them in original electronic form, and to place an immediate lien / hold on the tainted amount while an application under Section 107 BNSS 2023 is made to the competent Magistrate for attachment.

Safeguard: the hold is limited to the tainted proportion computed by proportional dilution (new ratio = dirty received / total balance post receipt). Innocent customer funds and commingled exchange liquidity pools are excluded from this direction.

Restoration of any amount later found untainted will be sought under Section 107 BNSS 2023.

This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.`
  }

  // Read-only means refused, not hidden: the auditor sees the control, presses
  // it, and gets an explicit refusal instead of a dead grey button.
  /** @param {() => void} action @returns {() => void} */
  function guard(action) {
    return () => {
      if (isAuditor) { toast.error('Refused — read-only compliance auditor mode'); return }
      action()
    }
  }

  async function dispatchAll() {
    if (!canDispatch) {
      toast.error('No institution could be resolved from this case graph — nothing to dispatch')
      return
    }
    try {
      const res = await api(`/api/v1/cases/${caseId}/generate-notice`, {
        method: 'POST',
        body: JSON.stringify({ target: rows.map(r => r.name).join(', ') }),
      })
      setMsg(res.notice)
      setNoticeFromServer(true)
      toast.success(`Notice generated for ${rows.length} institution${rows.length === 1 ? '' : 's'}`)
    } catch (err) {
      if (isBackendUnreachable(err)) {
        setMsg(buildNotice())
        setNoticeFromServer(false)
        toast.error('Backend unreachable — this is an unsigned draft, not a served notice')
        return
      }
      toast.error(`Dispatch rejected — ${String(err instanceof Error ? err.message : err).slice(0, 100)}`)
    }
  }

  function downloadPacket() {
    if (isAuditor) { toast.error('Refused — read-only compliance auditor mode'); return }
    const blob = new Blob([restorationPacket(caseId, rows)], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = restorationPacketFilename(caseId); a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="p-6 space-y-4">
      <h1 className="text-2xl font-bold text-cyan">Zero-Touch Action & Legal Dispatch Center</h1>
      <Narrator screen="dispatch" />
      {isAuditor && <div className="px-3 py-2 border border-amber-600 rounded text-amber-300 text-sm">Read-Only Compliance Auditor Mode — BSA Sec 63 Verification</div>}
      <div className="text-sm text-slate-400">Case: {caseId}</div>

      {loadError && (
        <div className="px-3 py-2 border border-red-700 bg-red-950/40 rounded text-sm text-red-300">
          Could not load the case graph — {loadError}. Nothing is dispatched without a case.
        </div>
      )}

      <div className="bg-panel border border-edge rounded p-4 space-y-2">
        <div className="font-bold">Identified Institutions</div>
        {rows.length === 0 && (
          <div className="text-xs text-amber-300">
            No addressee could be resolved from this case graph. Add the bank, UPI or exchange node before dispatching.
          </div>
        )}
        {rows.map(r => (
          <div key={`${r.kind}-${r.name}`} className="text-xs text-slate-300">
            {r.name} <span className="text-slate-500">({r.kind})</span> — {r.contact}
            {r.status ? <span className="block text-xs text-slate-500">{r.status}</span> : null}
          </div>
        ))}
      </div>

      <div className="bg-panel border border-edge rounded p-4">
        <div className="font-bold mb-2">Attached Evidence</div>
        {evidence.length === 0 && <div className="text-xs text-slate-400">No evidence object is attached to this case. The Section 63 dossier cannot be issued until one is uploaded.</div>}
        {evidence.map(e => (
          <div key={e.id} className="text-xs text-slate-400 break-all">
            {e.filename} — SHA-256: {e.sha256} — {e.size_bytes ?? '?'} bytes
          </div>
        ))}
      </div>

      <div className="bg-panel border border-edge rounded p-4">
        <div className="font-bold mb-2">Case Graph</div>
        <div className="text-xs text-slate-400">
          {caseData ? `${(caseData.nodes || []).length} nodes · ${(caseData.edges || []).length} edges` : loadError ? 'Not available' : 'Loading…'}
        </div>
      </div>

      <button onClick={guard(dispatchAll)} aria-disabled={isAuditor || !canDispatch} className={`px-4 py-2 bg-cyan text-black rounded font-semibold ${isAuditor || !canDispatch ? 'opacity-40 cursor-not-allowed' : ''}`}>
        Draft Legal Notice (Preview Only)
      </button>
      <button onClick={downloadPacket} aria-disabled={isAuditor} className={`px-4 py-2 bg-panel border border-edge rounded ${isAuditor ? 'opacity-40 cursor-not-allowed' : ''}`}>
        Generate BNSS Sec 107 Fund Restoration Packet
      </button>

      <div className="bg-panel border border-edge rounded p-4">
        <div className="flex items-center justify-between mb-2">
          <div className="font-bold">Notice Preview — BNSS 2023</div>
          <span className="text-xs text-slate-500">{noticeFromServer ? 'generated by the server' : 'draft preview — not served'}</span>
        </div>
        <pre className="text-xs leading-relaxed text-slate-400 bg-obsidian p-3 rounded whitespace-pre-wrap max-h-72 overflow-auto">{msg || buildNotice()}</pre>
      </div>
    </div>
  )
}
