'use client'
import { useEffect, useState } from 'react'
import { api, listDemoCases, isBackendUnreachable } from '../../../lib/api'
import { toast } from 'sonner'

export default function MyCases() {
  const [cases, setCases] = useState([])
  useEffect(() => {
    // Offline demo: complaints filed without the API live on this device and
    // must still show up here, otherwise the submit flow dead-ends.
    api('/api/v1/citizen/cases')
      .then(rows => setCases([...(Array.isArray(rows) ? rows : []), ...listDemoCases()]))
      .catch(err => {
        if (!isBackendUnreachable(err)) toast.error('Could not load cases')
        setCases(listDemoCases())
      })
  }, [])

  function copyEmail() {
    const text = 'Subject: Cyber Fraud Dispute - Lien Request\nI am reporting cyber fraud. Please place lien on disputed amount and escalate to Principal Nodal Officer.'
    navigator.clipboard.writeText(text)
    toast.success('Email copied')
  }

  // The packet is a real document: the button used to toast a success message
  // and produce nothing.
  function downloadRestorationPacket(c) {
    const text = `APPLICATION FOR RESTORATION OF PROPERTY
Section 106(1) BNSS 2023

Case ID: ${c.case_id}
Complainant: ${c.complainant?.name || ''}
Amount claimed: INR ${Number(c.amount_inr) || 0}
Date: ${new Date().toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })}

1. The applicant is the complainant in case ${c.case_id}.
2. The applicant seeks restoration of the untainted balance under Section 106(1) BNSS 2023.
3. The applicant will file an indemnity bond, the NCRP acknowledgement and the bank statement.

This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.`
    const blob = new Blob([text], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${c.case_id}_sec106_restoration.txt`; a.click()
    URL.revokeObjectURL(url)
    toast.success('Restoration packet downloaded')
  }

  function downloadCompLetter() {
    const letter = 'RBI Small-Value Fraud Compensation Request Letter (up to Rs 40,000)'
    const blob = new Blob([letter], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = 'rbi_compensation_letter.txt'; a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-emerald-400">My Cases</h1>
      {cases.length === 0 && (
        <div className="bg-slate-800 border border-slate-700 rounded p-4 text-sm text-slate-300 space-y-2">
          <div>You have not filed a complaint yet.</div>
          <a href="/citizen/helpdesk" className="inline-block px-3 py-1.5 bg-emerald-600 text-white rounded text-xs">Start a complaint</a>
        </div>
      )}
      {cases.map(c => (
        <div key={c.case_id} className="bg-slate-800 border border-slate-700 rounded p-4 space-y-3">
          <div className="font-mono text-emerald-300">{c.case_id}</div>
          <div className="text-sm">{c.scam_type} - ₹{c.amount_inr}</div>
          <div className="text-xs text-slate-400">{c.description}</div>
          {c.source === 'demo_fallback' && (
            <div className="text-xs text-amber-300">Offline demo record — stored on this device, submitted {c.created_at_ist} IST</div>
          )}
          {c.ncrp_id && <div className="text-xs text-slate-400">NCRP ID: {c.ncrp_id}</div>}
          <div className="text-xs font-bold text-emerald-300">RBI Zero-Liability Timeline</div>
          <ol className="list-decimal pl-5 text-xs text-slate-300 space-y-1">
            <li>0-24 Hours: Call 1930 + send same-day written email.</li>
            <li>Day 1-15: Bank internal grievance & nodal officer escalation.</li>
            <li>Day 30-90: RBI Integrated Ombudsman filing (strict 90-day limit).</li>
            <li>Post-Hold: BNSS Sec 503 restoration (Indemnity Bond, Bank Statement, NCRP Ack).</li>
          </ol>
          <div className="flex gap-2">
            <button onClick={copyEmail} className="px-3 py-1 bg-slate-700 text-white rounded text-xs">Copy Same-Day Bank Dispute Email</button>
            <button onClick={downloadCompLetter} className="px-3 py-1 bg-slate-700 text-white rounded text-xs">Download RBI Compensation Letter</button>
            <button onClick={() => downloadRestorationPacket(c)} className="px-3 py-1 bg-slate-700 text-white rounded text-xs">Download BNSS Sec 106 / Sec 503 Restoration Packet</button>
          </div>
        </div>
      ))}
    </div>
  )
}
