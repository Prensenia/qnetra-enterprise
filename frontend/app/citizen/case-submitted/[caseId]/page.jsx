'use client'
import { useParams } from 'next/navigation'
import { useEffect, useState } from 'react'
import { fetchCitizenCase } from '../../../../lib/api'
import { lookupBank } from '../../../../lib/bankHelplines'
import { t } from '../../../../lib/translations'

export default function CaseSubmitted() {
  const params = useParams()
  const caseId = params.caseId
  const [hash, setHash] = useState('')
  const [ts, setTs] = useState('')
  const [lang, setLang] = useState('en')
  const [record, setRecord] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    try { setLang(localStorage.getItem('qnetra_lang') || 'en') } catch {}
    setLoading(true)
    setError('')
    // The receipt must describe the case the server actually holds; reading only
    // on-device records left every live complaint with a blank receipt.
    fetchCitizenCase(caseId)
      .then(async rec => {
        if (cancelled) return
        setRecord(rec)
        if (!rec) {
          setError('No case with this id was found.')
          return
        }
        const stamp = rec.created_at_ist || rec.created_at || new Date().toISOString()
        setTs(new Date(stamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }))
        // Certify the complaint, not the clock: the same case data hashes to the
        // same digest every time the receipt is opened.
        const material = JSON.stringify({
          case_id: caseId,
          amount_inr: Number(rec.amount_inr) || 0,
          utrs: rec.utrs || [],
          evidence: rec.evidence || rec.evidence_hashes || [],
        })
        const buf = new TextEncoder().encode(material)
        const digest = await window.crypto.subtle.digest('SHA-256', buf)
        if (!cancelled) {
          setHash(Array.from(new Uint8Array(digest)).map(x => x.toString(16).padStart(2, '0')).join(''))
        }
      })
      .catch(err => { if (!cancelled) setError(String(err?.message || err).slice(0, 140)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [caseId])

  // The freeze card belongs on the receipt, not only on the form behind it:
  // the victim carries this screen to the bank.
  const bankInfo = lookupBank(record?.victim_bank || record?.complainant?.bank)

  function downloadReceipt() {
    const text = `Q-Netra Victim Acknowledgement Receipt\nCase ID: ${caseId}\nSHA-256: ${hash}\nIST Timestamp: ${ts}\n${bankInfo ? `Bank Fraud Desk: ${bankInfo.name} ${bankInfo.numbers.join(' / ')}\n` : ''}National Helpline: 1930\nStatutory Reference: Section 94 BNSS 2023\n`
    const blob = new Blob([text], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `${caseId}_receipt.txt`; a.click()
    URL.revokeObjectURL(url)
  }

  if (loading) return <div className="max-w-2xl mx-auto p-4 text-sm text-slate-400">Loading receipt…</div>

  return (
    <div className="max-w-2xl mx-auto space-y-4">
      <h1 className="text-2xl font-bold text-emerald-400">{t(lang, 'receiptTitle')}</h1>
      {error && (
        <div className="bg-red-950/50 border border-red-700 rounded p-4 text-sm text-red-200">
          {error} Keep the case id and call 1930. The acknowledgement can be re-downloaded once the case is reachable.
        </div>
      )}
      <div className="bg-slate-800 border border-slate-700 rounded p-4">
        <div className="text-sm">{t(lang, 'ackId')}: <span className="font-mono text-emerald-300">{caseId}</span></div>
        <div className="text-sm mt-1">{t(lang, 'shaHash')}: <span className="font-mono text-emerald-300 break-all">{hash || '—'}</span></div>
        <div className="text-sm mt-1">{t(lang, 'istTs')}: {ts || '—'}</div>
        <div className="text-sm mt-1">{t(lang, 'unit')}: {t(lang, 'unitName')}</div>
      </div>
      <div className="bg-slate-800 border border-emerald-700 rounded p-4">
        <h2 className="font-bold mb-2 text-emerald-300">{t(lang, 'freezeTitle')}</h2>
        <div className="text-sm">{t(lang, 'nationalHelpline')} <a href="tel:1930" className="underline font-bold">1930</a></div>
        {bankInfo && (
          <div className="text-sm mt-1">
            {bankInfo.name} {t(lang, 'bankDesk')} {bankInfo.numbers.map(n => <a key={n} href={`tel:${n}`} className="underline mr-2">{n}</a>)}
          </div>
        )}
        <a href="tel:1930" className="inline-block mt-3 px-4 py-2 bg-red-600 text-white rounded">{t(lang, 'call1930')}</a>
      </div>
      <div className="bg-slate-800 border border-slate-700 rounded p-4">
        <h2 className="font-bold mb-2">{t(lang, 'nextSteps')}</h2>
        <ol className="list-decimal pl-5 text-sm space-y-1 text-slate-300">
          <li>{t(lang, 'rs1')}</li>
          <li>{t(lang, 'rs2')}</li>
          <li>{t(lang, 'rs3')}</li>
          <li>{t(lang, 'rs4')}</li>
        </ol>
      </div>
      <button onClick={downloadReceipt} className="px-4 py-2 bg-emerald-600 text-white rounded">{t(lang, 'download')}</button>
      <p className="text-[11px] text-slate-400 border-t border-slate-700 pt-3">
        {t(lang, 'disclaimer')}
      </p>
    </div>
  )
}
