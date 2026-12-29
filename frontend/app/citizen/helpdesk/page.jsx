'use client'
import { useState, useEffect, useRef } from 'react'
import { createCitizenCase, uploadForm } from '../../../lib/api'
import { useRouter } from 'next/navigation'
import { toast } from 'sonner'
import QSahayakBot from '../../../components/QSahayakBot'
import { lookupBank, normalizeBank } from '../../../lib/bankHelplines'
import { SEEDED_DEMO_NARRATIVE, SEEDED_DEMO_UPI } from '../../../lib/citizenDemo'
import { t, LANGS } from '../../../lib/translations'
import { sessionGet } from '../../../lib/session'
import { Globe } from 'lucide-react'
import { computeSha256Hex } from '../../../hooks/useFileIngest'
import GoldenHourBanner from '../../../components/GoldenHourBanner'
import ErrorBanner from '../../../components/ErrorBanner'
import Button from '../../../components/ui/Button'
import Field from '../../../components/ui/Field'
import Narrator from '../../../components/Narrator'

/**
 * @typedef {{ scam_type: string, incident_time: string, narrative: string, victim_bank: string, victim_upi: string, suspect_upi: string, suspect_wallet: string, exchange: string, amount_inr: string, utrs: string[], time_approx: string, complainant_name: string, mobile: string, city: string, ncrp_id: string }} HelpdeskForm
 * @typedef {{ role: string, text: string }} HelpdeskMessage
 * @typedef {{ name: string, size: number, type: string }} AttachedFile
 */

/** @param {unknown} err @returns {{ message: string, status?: number }} */
function errorInfo(err) {
  /** @type {{ message?: string, status?: number }} */
  const e = err && typeof err === 'object' ? /** @type {{ message?: string, status?: number }} */ (err) : {}
  return { message: String(e.message || err || ''), status: typeof e.status === 'number' ? e.status : undefined }
}

const DEMO_FORM = {
  // Every field the form binds must exist here: a missing key turned a
  // controlled input into an uncontrolled one when the demo preset loaded.
  complainant_name: '',
  mobile: '',
  city: '',
  scam_type: 'Pig-Butchering / Fake Crypto Investment',
  incident_time: '',
  narrative: SEEDED_DEMO_NARRATIVE,
  victim_bank: 'HDFC Bank',
  victim_upi: SEEDED_DEMO_UPI,
  suspect_upi: 'desk.settlement99@okicici',
  suspect_wallet: 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE',
  exchange: 'CoinDCX (FIU-IND Registered)',
  amount_inr: '285000',
  utrs: ['432918475612'],
  time_approx: '',
  ncrp_id: '',
}

// The scripted Q-Sahayak conversation for the demo account. Kept in one place so
// the first load, a restored draft and the "Re-Load Demo Details" button can
// never disagree about what the judge is looking at.
const DEMO_MESSAGES = [
  { role: 'assistant', text: 'Namaste! I am Q-Sahayak. Take a deep breath—you are safe, and acting right now within the Golden Hour gives us the strongest chance to freeze your money.' },
  { role: 'user', text: 'Muje bahut dar lag raha hai, maine 20 minute pehle galti se ₹2,85,000 transfer kar diye fake crypto link pe, ghar pe kya bolunga' },
  { role: 'assistant', text: 'Bilkul ghabraiye mat. Aap akela nahi hain, aur 20 minute ke andar report karne par RBI Zero-Liability aur 1930 CFCFRMS lien hold ka sabse zyada chance hota hai. Pehle aapki bank ka naam batayein taaki main turant block number de sakun.' },
  { role: 'user', text: 'HDFC Bank se Google Pay kiya tha, mere paas bank statement CSV bhi hai' },
  { role: 'assistant', text: 'Bahut badhiya! Maine HDFC Bank ka 24x7 Fraud Block Desk (1800-1600 / 1800-2600) neeche khol diya hai. Aap apna bank statement attach karke Submit dabayein—main aapki 1930 call script aur Cyber Cell packet turant taiyaar kar raha hoon.' },
]

export default function CitizenHelpdesk() {
  const router = useRouter()
  // Held in state and filled after mount: reading localStorage during render
  // changed the banner markup between server and client (hydration mismatch).
  const [email, setEmail] = useState('')
  useEffect(() => {
    try { setEmail(sessionGet('qnetra_user_email') || '') } catch {}
  }, [])
  const isDemo = email === 'victim.demo@citizen.in'
  const storageKey = `qnetra_citizen_draft_${email}`

  const [step, setStep] = useState(1)
  const [lang, setLang] = useState('en')

  // Language survives a reload and carries across tabs, so the picker never
  // snaps back to English mid-demo.
  const langReady = useRef(false)
  useEffect(() => {
    try {
      const saved = localStorage.getItem('qnetra_lang')
      if (saved && LANGS.some(l => l.code === saved)) setLang(saved)
    } catch {}
    langReady.current = true
  }, [])
  useEffect(() => {
    if (!langReady.current) return
    try { localStorage.setItem('qnetra_lang', lang) } catch {}
    window.dispatchEvent(new Event('qnetra-lang'))
  }, [lang])
  const [form, setForm] = useState(/** @type {HelpdeskForm} */ ({ scam_type: 'UPI / QR Fraud', incident_time: '', narrative: '', victim_bank: '', victim_upi: '', suspect_upi: '', suspect_wallet: '', exchange: '', amount_inr: '', utrs: [''], time_approx: '', complainant_name: '', mobile: '', city: '', ncrp_id: '' }))
  // One message per rejected field. A blank submit marks the inputs instead of
  // doing nothing; the same map drives aria-describedby on each control.
  const [errors, setErrors] = useState(/** @type {Record<string, string>} */ ({}))
  const ocrInputRef = useRef(/** @type {HTMLInputElement | null} */ (null))
  const evidenceInputRef = useRef(/** @type {HTMLInputElement | null} */ (null))
  const [files, setFiles] = useState(/** @type {AttachedFile[]} */ ([]))
  const [fileObjects, setFileObjects] = useState(/** @type {File[]} */ ([]))
  const [messages, setMessages] = useState(/** @type {HelpdeskMessage[]} */ ([]))
  const [smsText, setSmsText] = useState('')
  const [ncrpId, setNcrpId] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [dragOver, setDragOver] = useState(false)
  const [ocrLoading, setOcrLoading] = useState(false)
  // A second tap on submit used to file the same complaint twice.
  const [submitting, setSubmitting] = useState(false)
  const [stateSel, setStateSel] = useState('')
  const [citySel, setCitySel] = useState('')
  const bankInfo = lookupBank(form.victim_bank)
  const ncrpValid = /^\d{14}$/.test(ncrpId)
  const ncrpI4C = ncrpValid && ncrpId.startsWith('3')

  // restore
  useEffect(() => {
    const raw = sessionStorage.getItem(storageKey)
    if (raw) {
      try {
        const d = JSON.parse(raw)
        // Only resume a draft that carries real user input; the default form
        // persisted during the first mount must not mask the demo preset.
        const hasContent = Boolean(d?.form?.narrative) || Boolean(d?.form?.utrs?.[0]) || Number(d?.step || 1) > 1
        if (hasContent) {
          if (d.step) setStep(d.step)
          // Merge the stored draft over the current default shape, so a draft
          // saved before a new field existed still fills that field.
          if (d.form) setForm(prev => ({ ...prev, ...d.form }))
          if (d.messages) setMessages(d.messages)
          if (d.files) setFiles(d.files)
          if (d.lang) setLang(d.lang)
          if (d.ncrpId) setNcrpId(d.ncrpId)
          return
        }
      } catch {}
    }
    if (isDemo) {
      setForm({ ...DEMO_FORM })
      setNcrpId('30811260048912')
      setMessages(DEMO_MESSAGES.map(m => ({ ...m })))
    }
  }, [email])

  // Q-Sahayak extracts a 14-digit NCRP acknowledgement from chat; carry it into
  // the dedicated field so the receipt and payload cite the number that was said.
  useEffect(() => {
    const digits = String(form.ncrp_id || '').replace(/\D/g, '').slice(0, 14)
    if (digits.length === 14 && digits !== ncrpId) setNcrpId(digits)
  }, [form.ncrp_id, ncrpId])

  // persist
  useEffect(() => {
    const draft = { step, form, messages, files, lang, ncrpId }
    sessionStorage.setItem(storageKey, JSON.stringify(draft))
  }, [step, form, messages, files, lang, ncrpId, storageKey])

  function resetForm() {
    setForm({ scam_type: 'UPI / QR Fraud', incident_time: '', narrative: '', victim_bank: '', victim_upi: '', suspect_upi: '', suspect_wallet: '', exchange: '', amount_inr: '', utrs: [''], time_approx: '', complainant_name: '', mobile: '', city: '', ncrp_id: '' })
    setErrors({})
    setNcrpId('')
    setFiles([])
    setFileObjects([])
    setMessages([])
    sessionStorage.removeItem(storageKey)
  }

  function loadDemo() {
    setForm({ scam_type: 'Pig-Butchering / Fake Crypto Investment', incident_time: '', narrative: SEEDED_DEMO_NARRATIVE, victim_bank: 'HDFC Bank', victim_upi: SEEDED_DEMO_UPI, suspect_upi: 'desk.settlement99@okicici', suspect_wallet: 'TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE', exchange: 'CoinDCX (FIU-IND Registered)', amount_inr: '285000', utrs: ['432918475612'], time_approx: '', complainant_name: '', mobile: '', city: '', ncrp_id: '' })
    setErrors({})
    setNcrpId('30811260048912')
    // Rewrite the saved draft as well, otherwise a stale draft keeps restoring
    // the old conversation over the scripted one on the next reload.
    setMessages(DEMO_MESSAGES.map(m => ({ ...m })))
    setStep(1)
    sessionStorage.removeItem(storageKey)
  }

  function parseSMS() {
    const t = smsText
    const amt = t.match(/(?:Rs\.?|INR|₹)\s*([\d,]+)/i)
    const utr = t.match(/\b\d{12}\b/)
    const upi = t.match(/[a-zA-Z0-9.\-_]+@[a-zA-Z]+/i)
    const bankMatch = t.match(/SBI|HDFC|ICICI|Axis|PNB|Kotak|BoB|Canara|Union|IndusInd|Yes|IDFC|Paytm/i)
    const newForm = { ...form }
    if (amt) newForm.amount_inr = amt[1].replace(/,/g, '')
    if (utr) newForm.utrs = [utr[0]]
    if (upi) newForm.suspect_upi = upi[0]
    if (bankMatch) newForm.victim_bank = normalizeBank(bankMatch[0]) || newForm.victim_bank
    setForm(newForm)
  }

  /** @param {File | null | undefined} file */
  async function handleOcrFile(file) {
    if (!file) return
    setOcrLoading(true)
    try {
      const { createWorker } = await import('tesseract.js')
      const worker = await createWorker('eng')
      const { data } = await worker.recognize(file)
      await worker.terminate()
      setSmsText(data.text || '')
      setTimeout(() => {
        const t = data.text || ''
        const amt = t.match(/(?:Rs\.?|INR|₹)\s*([\d,]+)/i)
        const utr = t.match(/\b\d{12}\b/)
        const upi = t.match(/[a-zA-Z0-9.\-_]+@[a-zA-Z]+/i)
        const bankMatch = t.match(/SBI|HDFC|ICICI|Axis|PNB|Kotak|BoB|Canara|Union|IndusInd|Yes|IDFC|Paytm/i)
        const newForm = { ...form }
        if (amt) newForm.amount_inr = amt[1].replace(/,/g, '')
        if (utr) newForm.utrs = [utr[0]]
        if (upi) newForm.suspect_upi = upi[0]
        if (bankMatch) newForm.victim_bank = normalizeBank(bankMatch[0]) || newForm.victim_bank
        setForm(newForm)
      }, 100)
    } catch (e) {
      toast.error('OCR failed')
    } finally {
      setOcrLoading(false)
    }
  }

  /** @param {File[]} fs */
  function handleFiles(fs) {
    // The complaint accepts at most 5 evidence hashes and each upload is capped
    // at 25 MB by the server. Refuse the excess here with a clear message instead
    // of letting the filing fail with a validation error later.
    const MAX_FILES = 5
    const MAX_BYTES = 25 * 1024 * 1024
    /** @type {File[]} */
    const accepted = []
    const room = Math.max(0, MAX_FILES - fileObjects.length)
    for (const f of fs) {
      if (accepted.length >= room) {
        toast.error(`You can attach up to ${MAX_FILES} files. Extra files were not added.`)
        break
      }
      if (f.size > MAX_BYTES) {
        toast.error(`${f.name} is larger than 25 MB and was not added.`)
        continue
      }
      accepted.push(f)
    }
    if (!accepted.length) return
    const mapped = accepted.map(f => ({ name: f.name, size: f.size, type: f.type }))
    setFiles(prev => [...prev, ...mapped])
    setFileObjects(prev => [...prev, ...accepted])
  }

  /**
   * Checks the fields this step needs and paints one message per empty input.
   * Returns false so the caller keeps the officer on the same step.
   * @param {string[]} keys
   * @returns {boolean}
   */
  function validate(keys) {
    /** @type {Record<string, string>} */
    const nextErrors = {}
    /** @param {unknown} value */
    const has = value => String(value || '').trim().length > 0
    if (keys.includes('complainant_name') && !has(form.complainant_name)) nextErrors.complainant_name = 'Enter your full name.'
    if (keys.includes('mobile') && !/^\d{10}$/.test(String(form.mobile || '').replace(/\D/g, ''))) nextErrors.mobile = 'Enter a 10-digit mobile number.'
    if (keys.includes('city') && !has(form.city)) nextErrors.city = 'Enter your city.'
    if (keys.includes('narrative') && !has(form.narrative)) nextErrors.narrative = 'Describe what happened.'
    if (keys.includes('victim_bank') && !has(form.victim_bank)) nextErrors.victim_bank = 'Choose the bank that was debited.'
    if (keys.includes('amount_inr') && !(Number(form.amount_inr) > 0)) nextErrors.amount_inr = 'Enter the amount lost.'
    if (keys.includes('utr')) {
      const utr = String(form.utrs?.[0] || '')
      if (!/^\d{12}$/.test(utr) && utr !== 'UNKNOWN_UTR_BANK_STATEMENT_PENDING') nextErrors.utr = 'Enter the 12-digit UTR, or choose I do not know.'
    }
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length) {
      toast.error('Check the highlighted fields before continuing.')
      return false
    }
    return true
  }

  /**
   * Upload each attachment to the live case and return the stored receipts.
   * One failed file is reported; it never stops the others or fakes a success.
   * @param {string} caseId
   * @param {string} uploadToken
   * @param {File[]} files
   * @param {{ sha256: string }[]} digests
   * @returns {Promise<{ id?: string, filename: string, sha256: string }[]>}
   */
  async function uploadEvidenceFiles(caseId, uploadToken, files, digests) {
    // A signed-in citizen owner is authorised by the bearer token, so every
    // attachment uses that path. The single-use upload token is only for an
    // anonymous filer: sending it alongside a bearer session burned it on the
    // first file and refused the second one with 403.
    const signedIn = Boolean(sessionGet('qnetra_token'))
    // Uploads start together, so two attachments cost one round trip instead of two.
    const results = await Promise.all(files.map(async (file, i) => {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('client_sha256', digests[i].sha256)
      if (uploadToken && !signedIn) fd.append('upload_token', uploadToken)
      try {
        const stored = await uploadForm(`/api/v1/citizen/cases/${caseId}/evidence`, fd)
        // The API returns server_sha256; keep sha256 only for older responses.
        const receiptSha = stored?.server_sha256 || stored?.sha256 || ''
        return { id: stored?.id, filename: file.name, sha256: receiptSha }
      } catch (uploadErr) {
        // 400 TAMPER_DETECTED is the only case that is a tamper claim; every
        // other status is reported as itself.
        const info = errorInfo(uploadErr)
        const tampered = info.status === 400 && info.message.includes('TAMPER_DETECTED')
        toast.error(tampered
          ? `Evidence rejected — the digest of ${file.name} did not match on the server`
          : `Case saved, but evidence upload failed (${info.status || 'network'}) — retry from My Cases`)
        return null
      }
    }))
    /** @type {{ id?: string, filename: string, sha256: string }[]} */
    const receipts = []
    for (const item of results) {
      if (item) receipts.push(item)
    }
    return receipts
  }

  async function submit() {
    if (submitting) return
    // Validate before marking the form busy: a blank field on a restored draft
    // used to leave the button stuck on "Filing…" with submitting set to true.
    if (!validate(['complainant_name', 'mobile', 'city', 'narrative', 'victim_bank', 'amount_inr', 'utr'])) return
    setSubmitting(true)
    setSubmitError('')
    try {
      // Hash every attachment on the device first: the same digest then travels
      // with the complaint whether it reaches FastAPI or is kept offline.
      // Hash all attachments together, so a multi-file complaint waits once.
      /** @type {{ name: string, size: number, sha256: string }[]} */
      const evidence = await Promise.all(fileObjects.map(async f => ({ name: f.name, size: f.size, sha256: await computeSha256Hex(f) })))
      // Attribute the complaint to the signed-in account instead of a hardcoded
      // demo name, and never send NaN for a blank amount.
      let stored = null
      try { stored = JSON.parse(sessionGet('qnetra_user') || 'null') } catch {}
      // The complainant's own details, never a placeholder. A complaint with a
      // false name, mobile or city is not something an IO can act on.
      const payload = {
        ...form,
        ncrp_id: ncrpId,
        amount_inr: Number(form.amount_inr) || 0,
        complainant_name: String(form.complainant_name || stored?.name || '').trim(),
        mobile: String(form.mobile || stored?.mobile || '').trim(),
        email: String(stored?.email || email || '').trim(),
        city: String(form.city || stored?.city || citySel || '').trim(),
        evidence_hashes: evidence.map(e => e.sha256),
      }
      if (!payload.email) {
        setSubmitError('Your account has no email address. Sign in again, then retry.')
        toast.error('Your account has no email address.')
        return
      }
      const res = await createCitizenCase(payload)
      // The receipt page reads the complaint with this token; it is kept for the
      // one tab that filed it and is not a login.
      if (res.receipt_token) sessionStorage.setItem(`qnetra_receipt_token_${res.case_id}`, res.receipt_token)

      // Evidence upload only applies to a live case; an offline case already
      // carries its hashes in the local record above. Only a file the server
      // accepted is recorded on the receipt; its digest is the server's own
      // answer, not a browser value presented as custody.
      const receiptFiles = res.demo ? [] : await uploadEvidenceFiles(res.case_id, res.upload_token, fileObjects, evidence)

      if (receiptFiles.length) {
        sessionStorage.setItem(`qnetra_receipt_${res.case_id}`, JSON.stringify(receiptFiles[0]))
      }
      if (receiptFiles.length) {
        toast.success(`Case registered — ${res.case_id}. Receipt and freeze request generated.`)
      } else if (fileObjects.length) {
        // Every attachment failed, so this is not a clean success.
        toast.warning(`Case registered — ${res.case_id}. No attachment was stored; retry the upload from My Cases.`)
      } else {
        toast.success(`Case registered — ${res.case_id}. No attachment was added.`)
      }
      sessionStorage.removeItem(storageKey)
      router.push(`/citizen/case-submitted/${res.case_id}`)
    } catch (err) {
      // Surface the server's reason (validation, auth) instead of a dead end.
      let detail = errorInfo(err).message.trim()
      try { detail = JSON.parse(detail).detail || detail } catch {}
      setSubmitError(detail && detail !== 'Submission failed'
        ? String(detail).slice(0, 160)
        : 'The server did not answer. Your draft is kept on this device. Check the connection and retry.')
      toast.error('Submission failed — see the message above')
    } finally {
      setSubmitting(false)
    }
  }

  /** @param {'suspect_upi' | 'suspect_wallet' | 'exchange' | 'utrs'} field @param {string | string[]} value */
  function setUnknown(field, value) {
    setForm(/** @type {HelpdeskForm} */ ({ ...form, [field]: value }))
  }

  function setNow() {
    const now = new Date()
    /** @param {number} n */
    const pad = n => String(n).padStart(2,'0')
    const val = `${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`
    setForm({ ...form, incident_time: val })
  }

  return (
    <div className="space-y-4">
      <div className="p-3 border border-emerald-700 rounded bg-emerald-950 text-emerald-200 flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-emerald-300">{t(lang,'title')}</h1>
          <p className="text-xs sm:text-sm mt-1">{t(lang,'emergency')} — {t(lang,'goldenHour')}</p>
        </div>
        <div className="flex gap-2 items-center flex-wrap">
          <div className="flex items-center gap-1 flex-wrap" role="group" aria-label="Language">
            <Globe size={13} className="text-emerald-300 mr-0.5" aria-hidden="true" />
            {LANGS.map(l => (
              <button
                key={l.code}
                type="button"
                onClick={() => setLang(l.code)}
                aria-pressed={lang === l.code}
                title={`${l.label} (${l.code})`}
                className={`min-h-[32px] px-2 py-1 rounded border text-xs transition-colors ${lang === l.code ? 'bg-emerald-600 border-emerald-400 text-white font-bold' : 'bg-slate-900 border-slate-600 text-slate-300 hover:border-emerald-500'}`}
              >
                {l.label}
              </button>
            ))}
          </div>
          <a href="tel:1930" className="min-h-[36px] px-3 py-1.5 bg-red-600 text-white rounded text-sm font-semibold">{t(lang,'call1930')}</a>
        </div>
      </div>
      {isDemo && (
        <div className="p-3 border border-emerald-700 rounded bg-emerald-950 text-emerald-200 text-sm flex items-center justify-between flex-wrap gap-2">
          <span>{t(lang,'demoBadge')}</span>
          <div className="flex flex-col sm:flex-row flex-wrap gap-2">
            <button onClick={loadDemo} className="px-3 py-1 bg-emerald-600 text-white rounded text-xs">{t(lang,'demoReload')}</button>
            <button onClick={resetForm} className="px-3 py-1 bg-slate-700 text-white rounded text-xs">{t(lang,'demoClear')}</button>
          </div>
        </div>
      )}

      <div className="bg-slate-800 border border-slate-700 rounded p-4 grid grid-cols-1 sm:grid-cols-3 gap-2">
        <div className="text-xs text-slate-400 sm:col-span-3">Your details — these go on the complaint and the receipt.</div>
        <Field id="complainant-name" label="Full name" error={errors.complainant_name}>
          <input id="complainant-name" value={form.complainant_name} onChange={e => setForm({ ...form, complainant_name: e.target.value })} placeholder="Full name" aria-invalid={Boolean(errors.complainant_name)} aria-describedby={errors.complainant_name ? 'complainant-name-error' : undefined} className={`w-full bg-slate-900 border rounded px-3 py-2 ${errors.complainant_name ? 'border-red-500' : 'border-slate-700'}`} />
        </Field>
        <Field id="mobile" label="Mobile number" error={errors.mobile}>
          <input id="mobile" value={form.mobile} onChange={e => setForm({ ...form, mobile: e.target.value })} placeholder="Mobile number" inputMode="tel" aria-invalid={Boolean(errors.mobile)} aria-describedby={errors.mobile ? 'mobile-error' : undefined} className={`w-full bg-slate-900 border rounded px-3 py-2 ${errors.mobile ? 'border-red-500' : 'border-slate-700'}`} />
        </Field>
        <Field id="city" label="City" error={errors.city}>
          <input id="city" value={form.city} onChange={e => setForm({ ...form, city: e.target.value })} placeholder="City" aria-invalid={Boolean(errors.city)} aria-describedby={errors.city ? 'city-error' : undefined} className={`w-full bg-slate-900 border rounded px-3 py-2 ${errors.city ? 'border-red-500' : 'border-slate-700'}`} />
        </Field>
      </div>

      <GoldenHourBanner incidentTime={form.incident_time} lang={lang} />

      <Narrator screen="helpdesk" lang={lang} />
      <div className="flex gap-2 text-xs">
        {[1, 2, 3].map(s => (
          <div key={s} className={`flex-1 p-2 rounded text-center ${step===s ? 'bg-emerald-600 text-white' : 'bg-slate-800 text-slate-400'}`}>
            {s===1 ? t(lang,'step1') : s===2 ? t(lang,'step2') : s===3 ? t(lang,'step3') : ''}
          </div>
        ))}
      </div>

      {(form.scam_type === 'APK / Remote Access Scam' || smsText.toLowerCase().includes('http') || smsText.toLowerCase().includes('apk')) && (
        <div className="p-3 border border-red-600 rounded bg-red-950 text-red-200 text-sm">
          Device Containment: Turn ON Airplane Mode, disconnect Wi-Fi, uninstall unknown APKs, revoke Accessibility/Device Admin permissions, do not enter UPI PINs until passwords reset.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-5 min-w-0">
          <QSahayakBot form={form} setForm={setForm} lang={lang} setLang={setLang} demoMode={isDemo} initialMessages={messages} onMessagesChange={setMessages} attachedFiles={files} onAttachFiles={handleFiles} />
        </div>
        <div className="lg:col-span-7 min-w-0 self-start bg-slate-800 border border-slate-700 rounded-xl p-4">
          <h2 className="text-lg font-bold text-emerald-400 mb-3">{step===1 ? t(lang,'step1') : step===2 ? t(lang,'step2') : t(lang,'step3')}</h2>
          {step === 1 && (
            <div className="space-y-3">
              <Field id="scam-type" label={t(lang,'scamType')}>
              <select id="scam-type" value={form.scam_type} onChange={e=>setForm({...form, scam_type: e.target.value})} className="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2">
                <option value="UPI / QR Fraud">{t(lang,'scamUpi')}</option>
                <option value="Pig-Butchering / Fake Crypto Investment">{t(lang,'scamPig')}</option>
                <option value="Digital Arrest / Impersonation">{t(lang,'scamArrest')}</option>
                <option value="APK / Remote Access Scam">{t(lang,'scamApk')}</option>
                <option value="Job / Task Scam">{t(lang,'scamJob')}</option>
              </select>
              </Field>
              <Field id="incident-time" label={`${t(lang,'incidentTime')} (IST UTC+5:30)`}>
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <input id="incident-time" type="datetime-local" max={new Date().toISOString().slice(0,16)} value={form.incident_time} onChange={e=>setForm({...form, incident_time: e.target.value})} className="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded px-3 py-2 text-slate-100 [color-scheme:dark]" />
                <button onClick={setNow} className="px-3 py-2 bg-slate-700 text-white rounded text-xs">{t(lang,'justNow')}</button>
                <button onClick={() => setForm({...form, incident_time: ''})} className="px-3 py-2 bg-slate-700 text-white rounded text-xs">{t(lang,'dontKnowTime')}</button>
              </div>
              </Field>
              <Field id="narrative" label={t(lang,'narrative')} error={errors.narrative}>
                <textarea id="narrative" value={form.narrative} onChange={e=>setForm({...form, narrative: e.target.value})} aria-invalid={Boolean(errors.narrative)} aria-describedby={errors.narrative ? 'narrative-error' : undefined} placeholder="What happened? Amount, UPI ID, bank and time — in English, Hindi or Punjabi. You can also paste the SMS you received." className={`w-full bg-slate-900 border rounded px-3 py-2 ${errors.narrative ? 'border-red-500' : 'border-slate-700'}`} rows={4} />
              </Field>
              <Button onClick={() => { if (validate(['narrative'])) setStep(2) }}>{t(lang,'next')}</Button>
            </div>
          )}
          {step === 2 && (
            <div className="space-y-3">
              <Field id="victim-bank" label={t(lang,'bank')} error={errors.victim_bank}>
              <select id="victim-bank" value={form.victim_bank} aria-invalid={Boolean(errors.victim_bank)} aria-describedby={errors.victim_bank ? 'victim-bank-error' : undefined} onChange={e=>setForm({...form, victim_bank: e.target.value})} className="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2">
                <option value="">{t(lang,'selectBank')}</option>
                <option>State Bank of India (SBI)</option>
                <option>HDFC Bank</option>
                <option>ICICI Bank</option>
                <option>Axis Bank</option>
                <option>Punjab National Bank (PNB)</option>
                <option>Kotak Mahindra Bank</option>
                <option>Bank of Baroda</option>
                <option>Canara Bank</option>
                <option>Union Bank of India</option>
                <option>IndusInd Bank</option>
                <option>Yes Bank</option>
                <option>IDFC First Bank</option>
                <option>Paytm Payments Bank</option>
                <option>Airtel Payments Bank</option>
                <option>Other Bank</option>
              </select>
              </Field>
              <button onClick={() => setForm({...form, victim_bank: 'UNKNOWN'})} className="px-2 py-1 text-xs border border-slate-600 rounded">{t(lang,'dontKnow')}</button>

              <Field id="victim-upi" label={t(lang,'victimUpi')}>
              <input id="victim-upi" value={form.victim_upi} onChange={e=>setForm({...form, victim_upi: e.target.value})} placeholder="e.g., yourname@okicici or mobile@ybl" className="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2" />
              </Field>

              <Field id="suspect-upi" label={t(lang,'suspectUpi')}>
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <input id="suspect-upi" value={form.suspect_upi} onChange={e=>setForm({...form, suspect_upi: e.target.value})} placeholder="e.g., scammer@paytm or 918273645512" className="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded px-3 py-2" />
                <button onClick={() => setUnknown('suspect_upi', 'UNKNOWN_SUSPECT_IDENTIFIER')} className="px-2 py-1 text-xs border border-slate-600 rounded">{t(lang,'dontKnow')}</button>
              </div>
              </Field>

              <Field id="suspect-wallet" label={t(lang,'suspectWallet')}>
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <input id="suspect-wallet" value={form.suspect_wallet} onChange={e=>setForm({...form, suspect_wallet: e.target.value})} placeholder="e.g., TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE (TRC-20)" className="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded px-3 py-2" />
                <button onClick={() => setUnknown('suspect_wallet', 'UNKNOWN_SUSPECT_IDENTIFIER')} className="px-2 py-1 text-xs border border-slate-600 rounded">{t(lang,'dontKnow')}</button>
              </div>
              </Field>

              <Field id="exchange" label={t(lang,'exchange')}>
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <select id="exchange" value={form.exchange} onChange={e=>setForm({...form, exchange: e.target.value})} className="flex-1 min-w-0 bg-slate-900 border border-slate-700 rounded px-3 py-2">
                  <option value="">None / Pure UPI-Bank Fraud</option>
                  <option>CoinDCX (FIU-IND Registered)</option>
                  <option>Mudrex (FIU-IND Registered)</option>
                  <option>ZebPay (FIU-IND Registered)</option>
                  <option>CoinSwitch</option>
                  <option>Binance Global</option>
                  <option>KuCoin</option>
                  <option>Bybit</option>
                  <option>Telegram / WhatsApp P2P Group</option>
                  <option>Other Platform</option>
                </select>
                <button onClick={() => setUnknown('exchange', 'UNKNOWN_PLATFORM')} className="px-2 py-1 text-xs border border-slate-600 rounded">{t(lang,'dontKnow')}</button>
              </div>
              </Field>

              <Field id="amount-inr" label={t(lang,'amount')} error={errors.amount_inr}>
              <input id="amount-inr" type="number" value={form.amount_inr} onChange={e=>setForm({...form, amount_inr: e.target.value})} placeholder="e.g., 45000" aria-invalid={Boolean(errors.amount_inr)} aria-describedby={errors.amount_inr ? 'amount-inr-error' : undefined} className={`w-full bg-slate-900 border rounded px-3 py-2 ${errors.amount_inr ? 'border-red-500' : 'border-slate-700'}`} />
              <div className="text-xs text-amber-300 mt-1">Claimed by victim. Not yet verified against a bank-signed document or the bank reply.</div>
              </Field>

              <Field id="utr" label={t(lang,'utr')} error={errors.utr}>
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <input id="utr" value={form.utrs[0] || ''} onChange={e=>setForm({...form, utrs: [e.target.value.replace(/\D/g,'').slice(0,12)]})} placeholder="e.g., 432918475612 (from bank SMS or UPI receipt)" pattern="\d{12}" inputMode="numeric" aria-invalid={Boolean(errors.utr)} aria-describedby={errors.utr ? 'utr-error' : undefined} className={`flex-1 min-w-0 bg-slate-900 border rounded px-3 py-2 ${errors.utr ? 'border-red-500' : 'border-slate-700'}`} />
                <button onClick={() => setUnknown('utrs', ['UNKNOWN_UTR_BANK_STATEMENT_PENDING'])} className="px-2 py-1 text-xs border border-slate-600 rounded">{t(lang,'dontKnow')}</button>
              </div>
              {form.utrs[0] === 'UNKNOWN_UTR_BANK_STATEMENT_PENDING' && <div className="text-xs text-emerald-300">No problem—your bank statement or SMS will have this, and officers can still trace using your bank account & timestamp.</div>}
              </Field>

              <Field id="ncrp-id" label={t(lang,'ncrp')}>
              <input id="ncrp-id" aria-label={t(lang,'ncrp')}
                value={ncrpId}
                onChange={e=>setNcrpId(e.target.value.replace(/\D/g,'').slice(0,14))}
                placeholder={t(lang,'ncrp')}
                inputMode="numeric"
                pattern="\d{14}"
                aria-invalid={ncrpId.length > 0 && !ncrpValid}
                aria-describedby="ncrp-help"
                className={`w-full bg-slate-900 border rounded px-3 py-2 ${ncrpId.length > 0 && !ncrpValid ? 'border-red-500' : ncrpId.length === 0 ? 'border-slate-700' : 'border-emerald-500'}`}
              />
              <div id="ncrp-help" className="text-xs">
                {ncrpId.length === 0 && <span className="text-slate-400">{t(lang,'ncrpHint')}</span>}
                {ncrpId.length > 0 && !ncrpValid && <span className="text-red-400">{t(lang,'ncrpInvalid').replace('{n}', String(ncrpId.length))}</span>}
                {ncrpValid && ncrpI4C && <span className="text-emerald-300">{t(lang,'ncrpI4c')}</span>}
                {ncrpValid && !ncrpI4C && <span className="text-amber-300">{t(lang,'ncrpOk')}</span>}
              </div>
              </Field>

              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <button onClick={()=>setStep(1)} className="px-3 py-2 bg-slate-700 text-white rounded">{t(lang,'back')}</button>
                <Button onClick={() => { if (validate(['victim_bank', 'amount_inr', 'utr'])) setStep(3) }}>{t(lang,'next')}</Button>
              </div>
            </div>
          )}
          {step === 3 && (
            <div className="space-y-3">
              {/* Read-only recap of what is about to be filed, so the last step
                  is a review and not just an upload box. */}
              <div className="border border-slate-700 rounded p-3 space-y-2 bg-slate-900/60">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2 text-xs">
                  {[
                    [t(lang,'scamType'), form.scam_type],
                    [t(lang,'amount'), form.amount_inr ? `₹${Number(form.amount_inr).toLocaleString('en-IN')} (claimed by victim)` : '—'],
                    [t(lang,'bank'), form.victim_bank || '—'],
                    [t(lang,'utr'), (form.utrs || []).filter(Boolean).join(', ') || '—'],
                    [t(lang,'suspectUpi'), form.suspect_upi || form.suspect_wallet || '—'],
                    [t(lang,'ncrp'), ncrpId || '—'],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <div className="text-xs uppercase tracking-wide text-slate-400">{label}</div>
                      <div className="text-slate-200 break-words">{value}</div>
                    </div>
                  ))}
                </div>
                <div>
                  <div className="text-xs uppercase tracking-wide text-slate-400">{t(lang,'narrative')}</div>
                  <p className="text-xs text-slate-300 leading-snug max-h-24 overflow-auto whitespace-pre-wrap">{form.narrative || '—'}</p>
                </div>
              </div>
              <Field id="evidence-upload" label={t(lang,'upload')}>
              <div className="text-xs text-amber-300 mb-1">Attached files and the amount above are claimed by victim until verified against a bank-signed document or the bank reply. Hashing proves a file did not change after upload, not that it is true.</div>
              <div
                onDragOver={e=>{e.preventDefault();setDragOver(true)}}
                onDragLeave={()=>setDragOver(false)}
                onDrop={e=>{e.preventDefault();setDragOver(false);handleFiles(Array.from(e.dataTransfer.files))}}
                className={`border-2 border-dashed rounded p-6 text-center ${dragOver ? 'border-emerald-500' : 'border-slate-600'}`}
              >
                {t(lang,'dragDrop')}
                <Button className="mt-2" onClick={() => evidenceInputRef.current?.click()}>{t(lang,'addFile')}</Button>
                <input ref={evidenceInputRef} type="file" multiple tabIndex={-1} className="sr-only" aria-label="Attach evidence files" aria-hidden="true" onChange={e=>{ handleFiles(Array.from(e.target.files || [])); e.target.value = '' }} />
              </div>
              </Field>
              {files.map((f,i) => <div key={i} className="text-xs text-slate-300">{f.name} ({Math.round(f.size/1024)}KB)</div>)}
              <p className="text-xs text-slate-400">Your draft is kept on this device until you submit. If the connection drops, your entries are not lost.</p>
              <details className="border border-slate-700 rounded p-2 text-xs">
                <summary className="cursor-pointer text-slate-300">{t(lang,'privacyTitle')}</summary>
                <p className="mt-1 text-slate-400 leading-snug">{t(lang,'privacyBody')}</p>
              </details>
              {submitError && (
                <ErrorBanner title="The complaint was not filed" message={submitError} onRetry={submit} />
              )}
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                <button onClick={()=>setStep(2)} className="px-3 py-2 bg-slate-700 text-white rounded">{t(lang,'back')}</button>
                <Button onClick={submit} disabled={submitting}>{submitting ? 'Filing…' : t(lang,'submit')}</Button>
              </div>
            </div>
          )}
        </div>
      </div>
      <details className="bg-slate-800 border border-slate-700 rounded-xl p-4">
        <summary className="cursor-pointer text-sm font-bold text-emerald-400">{t(lang,'smsDrawer')}</summary>
        <label htmlFor="sms-text" className="sr-only">{t(lang,'smsDrawer')}</label>
        <textarea id="sms-text" value={smsText} onChange={e=>setSmsText(e.target.value)} placeholder="Paste SMS/receipt..." className="w-full bg-slate-900 border border-slate-700 rounded px-3 py-2 text-sm mt-2" rows={3} />
        <div className="mt-2 flex flex-wrap gap-2 items-center">
          <button onClick={parseSMS} className="min-h-[36px] px-3 py-1.5 bg-emerald-600 text-white rounded text-sm">{t(lang,'autoFill')}</button>
          <Button variant="secondary" onClick={() => ocrInputRef.current?.click()}>
            {ocrLoading ? t(lang,'extracting') : t(lang,'ocrAdd')}
          </Button>
          <input ref={ocrInputRef} type="file" accept="image/*" tabIndex={-1} className="sr-only" aria-label="Add a receipt photo" aria-hidden="true" onChange={e=>{ handleOcrFile(e.target.files?.[0]); e.target.value = '' }} />
        </div>
      </details>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {[
          ['1', t(lang,'stepCard1Title'), t(lang,'stepCard1Body')],
          ['2', t(lang,'stepCard2Title'), t(lang,'stepCard2Body')],
          ['3', t(lang,'stepCard3Title'), t(lang,'stepCard3Body')],
        ].map(([n, title, body]) => (
          <div key={n} className="p-3 rounded-xl border border-slate-700 bg-slate-800">
            <div className="text-emerald-400 text-xs font-bold mb-1">{t(lang,'stepTag')} {n}</div>
            <div className="text-sm font-semibold text-slate-100">{title}</div>
            <div className="text-xs text-slate-400 mt-1 leading-relaxed">{body}</div>
          </div>
        ))}
      </div>
      {bankInfo && (
        <div className="p-3 border border-emerald-600 rounded bg-emerald-900 text-xs text-emerald-100">
          <div className="font-bold mb-1">{t(lang,'freezeCard')}</div>
          <div>{t(lang,'nationalHelpline')} <a href="tel:1930" className="underline">1930</a></div>
          <div>{bankInfo.name} {t(lang,'fraudDesk')} {bankInfo.numbers.map(n => <a key={n} href={`tel:${n}`} className="underline mr-2">{n}</a>)}</div>
        </div>
      )}
    </div>
  )
}
