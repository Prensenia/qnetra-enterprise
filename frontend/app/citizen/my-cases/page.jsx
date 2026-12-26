'use client'
import { useEffect, useState } from 'react'
import { api } from '../../../lib/api'
import ErrorBanner from '../../../components/ErrorBanner'
import Narrator from '../../../components/Narrator'
import { toast } from 'sonner'

/** @typedef {{ case_id: string, complainant?: { name?: string }, amount_inr?: number | string, scam_type?: string, description?: string, ncrp_id?: string }} CitizenCase */

export default function MyCases() {
  const [cases, setCases] = useState(/** @type {CitizenCase[]} */ ([]))
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  function load() {
    setLoading(true)
    setError('')
    api('/api/v1/citizen/cases')
      .then(rows => setCases(Array.isArray(rows) ? rows : []))
      .catch(err => {
        setCases([])
        setError(String(err instanceof Error ? err.message : err).slice(0, 160))
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [])

  // Copy a dispute email for this case, with its id and amount. When the
  // clipboard is blocked the same text is downloaded as a file, so the officer
  // or citizen still gets the document instead of a dead-end error.
  /** @param {CitizenCase} c */
  async function copyEmail(c) {
    const text = `Subject: Cyber Fraud Dispute - Lien Request - Case ${c.case_id}\n\nI am reporting cyber fraud in case ${c.case_id}\nComplainant: ${c.complainant?.name || ''}\nAmount claimed: INR ${Number(c.amount_inr) || 0}\n\nPlease place a lien on the disputed amount and escalate to the Principal Nodal Officer.\n`
    try {
      await navigator.clipboard.writeText(text)
      toast.success(`Dispute email for ${c.case_id} copied`)
    } catch {
      const blob = new Blob([text], { type: 'text/plain' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url; a.download = `${c.case_id}_bank_dispute_email.txt`; a.click()
      URL.revokeObjectURL(url)
      toast.error(`Clipboard blocked — dispute email for ${c.case_id} downloaded as a text file instead`)
    }
  }

  // The packet is a real document: the button used to toast a success message
  // and produce nothing.
  /** @param {CitizenCase} c */
  function downloadRestorationPacket(c) {
    const text = `APPLICATION FOR RESTORATION OF PROPERTY
Section 107 BNSS 2023

Case ID: ${c.case_id}
Complainant: ${c.complainant?.name || ''}
Amount claimed: INR ${Number(c.amount_inr) || 0}
Date: ${new Date().toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })}

1. The applicant is the complainant in case ${c.case_id}.
2. The applicant seeks restoration of the untainted balance under Section 107 BNSS 2023 (attachment, forfeiture or restoration of property).
3. The applicant will file an indemnity bond, the NCRP acknowledgement and the bank statement.

This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.`
    const blob = new Blob([text], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${c.case_id}_sec107_restoration.txt`; a.click()
    URL.revokeObjectURL(url)
    toast.success('Restoration packet downloaded')
  }

  /** @param {CitizenCase} c */
  function downloadCompLetter(c) {
    const letter = `RBI SMALL-VALUE FRAUD COMPENSATION REQUEST LETTER
Limited Liability of Customers in Unauthorised Electronic Banking Transactions, 2017

To: The Branch Manager / Principal Nodal Officer
Subject: Compensation request for unauthorised cyber fraud in case ${c.case_id}

Case ID: ${c.case_id}
Complainant: ${c.complainant?.name || ''}
Amount claimed: INR ${Number(c.amount_inr) || 0}
Date: ${new Date().toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })}

Sir / Madam,

1. I report an unauthorised electronic transfer from my account in the cyber fraud
   described above. The complaint was filed on Q-Netra and I have called 1930.
2. I request zero-liability treatment for the disputed amount under the RBI circular
   on customer protection (2017), and credit of the amount under the RBI small-value
   fraud compensation scheme.
3. The transaction intimation, bank statement, NCRP acknowledgement and written dispute
   are enclosed or will be produced on request.
4. Please confirm the status of the lien hold and the compensation decision in writing.

This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.`
    const blob = new Blob([letter], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${c.case_id}_rbi_compensation_letter.txt`; a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-emerald-400">My Cases</h1>
      <Narrator screen="my-cases" />
      {error && <ErrorBanner title="Your cases could not be loaded" message={error} onRetry={load} retrying={loading} />}
      {!loading && !error && cases.length === 0 && (
        <div className="bg-slate-800 border border-slate-700 rounded p-4 text-sm text-slate-300 space-y-2">
          <div>You have not filed a complaint yet.</div>
          <a href="/citizen/helpdesk" className="inline-block min-h-[40px] px-3 py-2 bg-emerald-600 text-white rounded text-sm font-semibold">Start a complaint</a>
        </div>
      )}
      {cases.map(c => (
        <div key={c.case_id} className="bg-slate-800 border border-slate-700 rounded p-4 space-y-3">
          <div className="font-mono text-emerald-300">{c.case_id}</div>
          <div className="text-sm">{c.scam_type} - ₹{c.amount_inr}</div>
          <div className="text-xs text-slate-400">{c.description}</div>
          {c.ncrp_id && <div className="text-xs text-slate-400">NCRP ID: {c.ncrp_id}</div>}
          <div className="text-sm font-bold text-emerald-300">What to do next</div>
          <div className="text-xs text-slate-400">Bank dispute and restoration timeline under the RBI circular and BNSS 2023.</div>
          <ol className="list-decimal pl-5 text-sm text-slate-300 space-y-1.5">
            <li>Within 24 hours: call 1930 and send the bank dispute email.</li>
            <li>Days 1–15: follow the bank’s grievance process, then contact its nodal officer if needed.</li>
            <li>RBI Integrated Ombudsman: the 90-day filing period runs from the end of the bank’s applicable response timeline or its last communication, whichever is later. An unsatisfactory bank response can be challenged before that timeline expires.</li>
            <li>After a lien hold: apply for restoration of untainted money under Section 107 BNSS 2023 with the indemnity bond, bank statement and NCRP acknowledgement.</li>
          </ol>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => copyEmail(c)} className="min-h-[40px] px-3 py-2 bg-slate-700 text-white rounded text-sm">Copy Same-Day Bank Dispute Email</button>
            <button onClick={() => downloadCompLetter(c)} className="min-h-[40px] px-3 py-2 bg-slate-700 text-white rounded text-sm">Download RBI Compensation Letter</button>
            <button onClick={() => downloadRestorationPacket(c)} className="min-h-[40px] px-3 py-2 bg-slate-700 text-white rounded text-sm">Download BNSS Sec 107 Restoration Packet</button>
          </div>
        </div>
      ))}
    </div>
  )
}
