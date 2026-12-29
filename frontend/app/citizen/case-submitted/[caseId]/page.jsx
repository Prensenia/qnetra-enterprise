'use client'
import { useParams } from 'next/navigation'
import { useEffect, useState } from 'react'
import { fetchCitizenCase } from '../../../../lib/api'
import { lookupBank } from '../../../../lib/bankHelplines'
import { t } from '../../../../lib/translations'
import Narrator from '../../../../components/Narrator'

export default function CaseSubmitted() {
  const params = useParams()
  const caseId = String(params.caseId)
  // Digest of the file the helpdesk uploaded for this case, as the server
  // recorded it. There is no case-metadata hash any more: a receipt that certifies
  // something other than the file is not evidence.
  const [receipts, setReceipts] = useState(/** @type {Array<{ id?: string, sha256: string, filename?: string }>} */ ([]))
  const [ts, setTs] = useState('')
  const [lang, setLang] = useState('en')
  const [record, setRecord] = useState(/** @type {{ victim_bank?: string, complainant?: { bank?: string }, created_at_ist?: string, created_at?: string, nodes?: Array<{ type?: string, metadata?: { bank?: string } }>, evidence?: Array<{ id?: string, sha256?: string, filename?: string }> } | null} */ (null))
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    try { setLang(localStorage.getItem('qnetra_lang') || 'en') } catch {}
    setLoading(true)
    setError('')
    // The receipt must describe the case the server actually holds; reading only
    // on-device records left every live complaint with a blank receipt.
    fetchCitizenCase(caseId, sessionStorage.getItem(`qnetra_receipt_token_${caseId}`) || '')
      .then(async rec => {
        if (cancelled) return
        setRecord(rec)
        if (!rec) {
          setError('No case with this id was found.')
          return
        }
        const stamp = rec.created_at_ist || rec.created_at || new Date().toISOString()
        setTs(new Date(stamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }))
        try {
          // The server holds every evidence row for this case, so the receipt
          // lists all of them, not just the first one stored by this tab.
          if (Array.isArray(rec.evidence) && rec.evidence.length) {
            if (!cancelled) setReceipts(rec.evidence.map((/** @type {{ id?: string, sha256?: string, filename?: string }} */ row) => ({ id: row.id, sha256: row.sha256 || '', filename: row.filename })))
          } else {
            const saved = JSON.parse(sessionStorage.getItem(`qnetra_receipt_${caseId}`) || 'null')
            if (!cancelled) setReceipts(saved?.sha256 ? [saved] : [])
          }
        } catch {}
      })
      .catch(err => { if (!cancelled) setError(String(err instanceof Error ? err.message : err).slice(0, 140)) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [caseId])

  // The freeze card belongs on the receipt, not only on the form behind it:
  // the victim carries this screen to the bank. The complaint stores the bank
  // on its victim node, so read that when the top-level field is absent.
  const victimNode = (record?.nodes || []).find(n => /bank/i.test(String(n.type || '')))
  const bankInfo = lookupBank(record?.victim_bank || record?.complainant?.bank || victimNode?.metadata?.bank)

  function downloadReceipt() {
    const evidenceLines = receipts.length
      ? receipts.map(r => `Evidence ID: ${r.id || 'not recorded'}\nUploaded file SHA-256: ${r.sha256 || 'not recorded'}${r.filename ? `\nAttached file: ${r.filename}` : ''}`).join('\n')
      : 'Uploaded file SHA-256: no file attached'
    const text = `Q-Netra Victim Acknowledgement Receipt\nCase ID: ${caseId}\n${evidenceLines}\nSource status: victim-declared amount and uploaded files are claimed by victim until verified against a bank-signed document or the bank reply. The SHA-256 digest proves the file did not change after upload, not that its contents are true.\nIST Timestamp: ${ts}\n${bankInfo ? `Bank Fraud Desk: ${bankInfo.name} ${bankInfo.numbers.join(' / ')}\n` : ''}National Helpline: 1930\nStatutory Reference: Section 94 BNSS 2023\n`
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
      <Narrator screen="receipt" lang={lang} />
      {error && (
        <div className="bg-red-950/50 border border-red-700 rounded p-4 text-sm text-red-200">
          {error} Keep the case id and call 1930. The acknowledgement can be re-downloaded once the case is reachable.
        </div>
      )}
      <div className="bg-slate-800 border border-slate-700 rounded p-4">
        <div className="text-sm">{t(lang, 'ackId')}: <span className="font-mono text-emerald-300">{caseId}</span></div>
        {receipts.length === 0 && (
          <div className="text-sm mt-1">Uploaded file SHA-256: <span className="text-amber-300">no file attached</span></div>
        )}
        {receipts.map((fileReceipt, index) => (
          <div key={fileReceipt.id || index} className="mt-2 pt-2 border-t border-slate-700 space-y-1">
            <div className="text-sm">Uploaded file SHA-256: <span className="font-mono text-emerald-300 break-all">{fileReceipt.sha256}</span></div>
            {fileReceipt.id && <div className="text-sm">Evidence ID: <span className="font-mono break-all">{fileReceipt.id}</span></div>}
            {fileReceipt.filename && <div className="text-sm">Attached file: <span className="font-mono break-all">{fileReceipt.filename}</span></div>}
          </div>
        ))}
        <div className="text-xs text-amber-300 mt-2">
          Source status: victim-declared amount and uploaded files are claimed by victim until verified against a bank-signed document or the bank reply. The SHA-256 digest proves the file did not change after upload, not that its contents are true.
        </div>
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
      <div className="bg-slate-800 border border-slate-700 rounded p-4">
        <h2 className="font-bold mb-1">{t(lang, 'privacyTitle')}</h2>
        <p className="text-xs text-slate-300 leading-snug">{t(lang, 'privacyBody')}</p>
      </div>
      <button onClick={downloadReceipt} className="px-4 py-2 bg-emerald-600 text-white rounded">{t(lang, 'download')}</button>
      {/* The statutory line is printed once, by the fixed footer. */}
    </div>
  )
}
