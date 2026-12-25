'use client'

/**
 * The subset of the Web Speech Recognition API this screen calls.
 * @typedef {Object} SpeechRecognitionLike
 * @property {string} lang
 * @property {boolean} continuous
 * @property {boolean} interimResults
 * @property {(event: { results?: { [index: number]: { [index: number]: { transcript?: string } } } }) => void} onresult
 * @property {() => void} onend
 * @property {(event: { error?: string }) => void} onerror
 * @property {() => void} start
 * @property {() => void} stop
 */
import { useState, useRef, useEffect } from 'react'
import { Mic, MicOff, Volume2, VolumeX, Bot, Paperclip, Type } from 'lucide-react'
import { toast } from 'sonner'
import { t, LANGS } from '../lib/translations'
import { buildLocalReply } from '../lib/qsahayakEngine'
import { normalizeBank } from '../lib/bankHelplines'
import { composeNarrative, isAutoNarrative, QUICK_REPLY_DEFAULTS, SEEDED_DEMO_UPI } from '../lib/citizenDemo'
import GoldenHourBanner from './GoldenHourBanner'
import { A11Y_EVENT, readA11y, toggleA11y } from '../lib/a11y'

/**
 * @typedef {{ role: string, text: string, content?: string }} ChatMessage
 * @typedef {{ scam_type: string, incident_time: string, narrative: string, victim_bank: string, victim_upi: string, suspect_upi: string, suspect_wallet: string, exchange: string, amount_inr: string, utrs: string[], time_approx: string, complainant_name: string, mobile: string, city: string, ncrp_id: string }} CitizenForm
 */

/**
 * @param {string} msg
 * @param {CitizenForm} form
 * @param {string} lang
 * @param {ChatMessage[]} [history]
 */
function fallbackReply(msg, form, lang, history = []) {
  const m = msg.toLowerCase()
  let reply = 'Take a deep breath. You are not alone. Acting within the Golden Hour gives the strongest chance to freeze funds.'
  if ((m.includes('hi') || m.includes('hello') || m.includes('namaste')) && history.length <= 1) reply = 'Namaste! I am Q-Sahayak. I am here to help you. Take a deep breath.'
  else if (m.includes('joke') || m.includes('hasao')) reply = 'Why did the computer go to the doctor? Because it had a virus! Now, let us secure your account.'
  else if (m.includes('dar') || m.includes('scared') || m.includes('panic')) reply = 'I hear you. It is completely normal to feel scared. You are not alone. We will act step by step.'
  else if (m.includes('called') || m.includes('1930')) reply = 'Good job calling 1930. That is the right first step.'
  else if (m.includes('don') && m.includes('know')) reply = 'No problem at all. We can proceed with the information we have.'
  else if (m.includes('helpful') || m.includes('how') || m.includes('work') || m.includes('what will')) reply = 'Q-Netra helps freeze funds during the Golden Hour by structuring your UTR and bank trail for 1930 / CFCFRMS and auto-dispatching BNSS Sec 94 notices to banks and exchanges. Please share your bank name or amount lost next.'
  else if (!form.victim_bank) reply += ' First, which bank or UPI app did you use, and roughly how much money was lost?'
  else if (!form.narrative) reply += ' Can you briefly describe how the scam happened?'
  else if (!(form.utrs && form.utrs[0]) && !form.suspect_upi) reply += ' Do you have the 12-digit UTR or suspect UPI/wallet? If not, type I don\'t know.'
  else reply += ' I have captured details. Please review and submit.'
  const lastBot = [...history].reverse().find(h => h.role === 'assistant')?.content
  if (lastBot && reply === lastBot) reply = 'Let us continue. ' + reply
  return { reply, extracted_fields: {}, quick_replies: ['I don\'t know the UTR', 'I don\'t have the suspect ID', 'I already called 1930', 'Help me fill the form'], emotion_state: 'calming' }
}

/**
 * @param {{ form: CitizenForm, setForm: import('react').Dispatch<import('react').SetStateAction<CitizenForm>>, lang: string, setLang: (lang: string) => void, demoMode?: boolean, initialMessages?: ChatMessage[], onMessagesChange?: (messages: ChatMessage[]) => void, attachedFiles?: Array<{ name: string, size: number }>, onAttachFiles?: (files: File[]) => void }} props
 */
export default function QSahayakBot({ form, setForm, lang, setLang, demoMode, initialMessages, onMessagesChange, attachedFiles = [], onAttachFiles }) {
  const [chat, setChat] = useState(/** @type {ChatMessage[]} */ (initialMessages && initialMessages.length ? initialMessages : [{ role: 'assistant', text: 'Namaste! I am Q-Sahayak. Take a deep breath.' }]))
  // Two-way sync with the parent without fighting it: whatever chat we emit is
  // remembered by reference, so the echo coming back is ignored, while an
  // authored list (restored draft, demo reload) replaces the conversation.
  const lastEmittedRef = useRef(/** @type {ChatMessage[] | null} */ (null))
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [listening, setListening] = useState(false)
  const [voiceMode, setVoiceMode] = useState(false)
  const [quickReplies, setQuickReplies] = useState(['I lost money on UPI', 'Muje dar lag raha hai', 'Tell me a quick joke to relax', 'I don\'t know my UTR'])
  const [emotion, setEmotion] = useState('calming')
  const [engineMode, setEngineMode] = useState('on-device')
  const [debugReason, setDebugReason] = useState('')
  const [a11y, setA11y] = useState(false)
  useEffect(() => {
    setA11y(readA11y())
    /** @param {Event} e */
    const onChange = (e) => setA11y(Boolean(/** @type {CustomEvent} */ (e).detail?.on))
    window.addEventListener(A11Y_EVENT, onChange)
    return () => window.removeEventListener(A11Y_EVENT, onChange)
  }, [])
  const recRef = useRef(/** @type {SpeechRecognitionLike | null} */ (null))
  const bottomRef = useRef(/** @type {HTMLDivElement | null} */ (null))
  const listRef = useRef(/** @type {HTMLDivElement | null} */ (null))
  useEffect(() => {
    lastEmittedRef.current = chat
    if (onMessagesChange) onMessagesChange(chat)
  }, [chat, onMessagesChange])
  useEffect(() => {
    if (!initialMessages?.length) return
    if (initialMessages === lastEmittedRef.current) return
    lastEmittedRef.current = initialMessages
    setChat(initialMessages)
  }, [initialMessages])
  const fileRef = useRef(/** @type {HTMLInputElement | null} */ (null))

  const speechLang = (lang === 'hi' ? 'hi-IN' : lang === 'pa' ? 'pa-IN' : lang === 'ta' ? 'ta-IN' : lang === 'te' ? 'te-IN' : lang === 'bn' ? 'bn-IN' : 'en-IN')

  // Chips follow the page language even before the first reply arrives.
  useEffect(() => { setQuickReplies(QUICK_REPLY_DEFAULTS[lang] || QUICK_REPLY_DEFAULTS.en) }, [lang])
  // Scroll the message list only. scrollIntoView also scrolled the whole page,
  // which opened the helpdesk past its emergency banner and language bar.
  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [chat, loading])
  useEffect(() => {
    if (process.env.NEXT_PUBLIC_QSAHAYAK_REMOTE !== '1') return
    fetch('/api/q-sahayak', { signal: AbortSignal.timeout(15000) }).then(r => r.json()).then(d => {
      if (d.engine_mode) setEngineMode(d.engine_mode)
      if (d.debug_reason) setDebugReason(d.debug_reason)
    }).catch(() => {})
  }, [])

  const canSpeak = () => typeof window !== 'undefined' && 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance === 'function'

  useEffect(() => {
    if (!voiceMode || !chat.length || !canSpeak()) return
    const last = chat[chat.length-1]
    if (last.role !== 'assistant') return
    try {
      const u = new window.SpeechSynthesisUtterance(last.text)
      u.lang = speechLang
      window.speechSynthesis.cancel()
      window.speechSynthesis.speak(u)
    } catch {
      setVoiceMode(false)
      toast.error('Voice readout is unavailable in this browser')
    }
  }, [chat, voiceMode, speechLang])

  /** @param {string} text */
  function speak(text) {
    if (!canSpeak()) { toast.error('Voice readout is unavailable in this browser'); return }
    try {
      const u = new window.SpeechSynthesisUtterance(text)
      u.lang = speechLang
      window.speechSynthesis.cancel()
      window.speechSynthesis.speak(u)
    } catch {
      toast.error('Voice readout is unavailable in this browser')
    }
  }

  function toggleMic() {
    if (listening) { try { recRef.current?.stop() } catch {} ; setListening(false); return }
    // Chrome exposes the recogniser as a window constructor that the DOM types
    // do not declare. This local shape names only the members this screen uses.
    const speechWindow = typeof window !== 'undefined'
      ? /** @type {Window & { SpeechRecognition?: new () => SpeechRecognitionLike, webkitSpeechRecognition?: new () => SpeechRecognitionLike }} */ (/** @type {unknown} */ (window))
      : null
    const SR = speechWindow ? (speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition) : null
    if (!SR) { toast.error('Voice input needs Chrome or Edge — type your message instead'); return }
    let rec
    try {
      rec = new SR()
    } catch {
      toast.error('Voice input could not start — type your message instead')
      return
    }
    rec.lang = speechLang
    rec.continuous = false
    rec.interimResults = false
    rec.onresult = (e) => { setInput(e.results?.[0]?.[0]?.transcript || ''); setListening(false) }
    rec.onend = () => setListening(false)
    rec.onerror = (e) => {
      setListening(false)
      const denied = ['not-allowed', 'service-not-allowed'].includes(String(e?.error || ''))
      toast.error(denied ? 'Microphone permission blocked — allow it in the browser, or type instead' : 'Voice input failed — type your message instead')
    }
    recRef.current = rec
    try {
      rec.start()
      setListening(true)
    } catch {
      setListening(false)
      toast.error('Voice input could not start — type your message instead')
    }
  }

  // Server fields use API names (bank_name, suspect_id); the form uses its own.
  /** @param {Record<string, string | number | undefined> | null | undefined} fields */
  function applyExtracted(fields) {
    if (!fields) return
    setForm(f => {
      const next = { ...f }
      if (fields.scam_type) next.scam_type = String(fields.scam_type)
      const detectedBank = normalizeBank(fields.bank_name) || normalizeBank(fields.victim_bank)
      if (detectedBank) next.victim_bank = detectedBank
      if (fields.amount_inr) next.amount_inr = String(fields.amount_inr)
      if (fields.suspect_upi) next.suspect_upi = String(fields.suspect_upi)
      if (fields.suspect_wallet) next.suspect_wallet = String(fields.suspect_wallet)
      if (fields.vasp_name) next.exchange = String(fields.vasp_name)
      if (fields.utr && !String(fields.utr).startsWith('UNKNOWN')) next.utrs = [String(fields.utr)]
      // A 14-digit NCRP acknowledgement typed into chat has to reach the form's
      // own field, or the receipt and payload would drop what the citizen said.
      if (fields.ncrp_id && /^\d{14}$/.test(String(fields.ncrp_id))) next.ncrp_id = String(fields.ncrp_id)
      if (fields.suspect_id) {
        if (String(fields.suspect_id).includes('@')) next.suspect_upi = String(fields.suspect_id)
        else next.suspect_wallet = String(fields.suspect_id)
      }
      // The seeded story must never sit under a recap of the sentence the citizen
      // just typed: rebuild the narrative from the extracted facts.
      if (detectedBank && f.victim_upi === SEEDED_DEMO_UPI && detectedBank !== normalizeBank(f.victim_bank)) next.victim_upi = ''
      if ((fields.amount_inr || detectedBank || fields.utr) && isAutoNarrative(f.narrative, f)) next.narrative = composeNarrative(next)
      return next
    })
  }

  /** @param {string} [msgOverride] */
  async function send(msgOverride) {
    const msg = msgOverride || input
    if (!msg.trim() && attachedFiles.length === 0) return
    setInput('')
    const newChat = [...chat, { role: 'user', text: msg || '(file attached)' }]
    setChat(newChat)
    setLoading(true)
    // On-device path: the message never leaves the browser, so the badge above is
    // a statement of fact and the answer arrives in a moment, not a round trip.
    if (process.env.NEXT_PUBLIC_QSAHAYAK_REMOTE !== '1') {
      const local = buildLocalReply({
        message: msg,
        history: newChat.map(m => ({ role: m.role, content: m.text })),
        currentForm: form,
        language: speechLang,
      })
      await new Promise(r => setTimeout(r, 140))
      setChat(c => [...c, { role: 'assistant', text: local.reply }])
      if (local.extracted_fields) applyExtracted(local.extracted_fields)
      if (local.quick_replies) setQuickReplies(local.quick_replies)
      setEngineMode('on-device')
      setDebugReason('')
      setLoading(false)
      return
    }
    try {
      const res = await fetch('/api/q-sahayak', {
        signal: AbortSignal.timeout(30000),
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: msg, history: newChat.map(m => ({ role: m.role, content: m.text })), current_form: form, language: speechLang }),
      })
      if (!res.ok) throw new Error('fail')
      const data = await res.json()
      const botReply = data.reply || data.message || data.response || data.answer || "I'm here with you. Tell me what happened and which bank or app was involved."
      setChat(c => [...c, { role: 'assistant', text: botReply }])
      if (data.extracted_fields) applyExtracted(data.extracted_fields)
      if (data.quick_replies) setQuickReplies(data.quick_replies)
      if (data.engine_mode) setEngineMode(data.engine_mode)
      if (data.debug_reason) setDebugReason(data.debug_reason)
    } catch {
      const data = fallbackReply(msg, form, speechLang, newChat)
      setChat(c => [...c, { role: 'assistant', text: data.reply }])
      if (data.extracted_fields) applyExtracted(data.extracted_fields)
      if (data.quick_replies) setQuickReplies(data.quick_replies)
      setEngineMode('local-fallback')
      setDebugReason('network or parse error')
    } finally {
      setLoading(false)
    }
  }

  /** @param {import('react').ChangeEvent<HTMLInputElement>} e */
  function handleFiles(e) {
    const fs = Array.from(e.target.files || [])
    // The chat paperclip feeds the same attachment list the complaint submits;
    // it used to keep a private list that was never uploaded anywhere.
    if (fs.length && onAttachFiles) {
      onAttachFiles(fs)
      toast.success(`${fs.length} file(s) attached to this complaint`)
    }
  }

  const ringColor = emotion === 'urgent_action' ? 'ring-amber-500' : emotion === 'guiding' ? 'ring-cyan-500' : 'ring-emerald-500'

  return (
    <div className={`bg-slate-800 border border-slate-700 rounded-xl p-4 flex flex-col h-full ${a11y ? 'a11y-boost' : ''}`}>
      <div className="flex justify-between items-center mb-3 flex-wrap gap-2 min-w-0">
        <div className="flex items-center gap-3">
          <div className={`w-10 h-10 rounded-full bg-slate-900 border-2 ${ringColor} flex items-center justify-center animate-pulse`}>
            <Bot className="text-cyan" size={20} />
          </div>
          <div>
            <div className="font-bold text-cyan">Q-Sahayak</div>
            <div className="text-xs text-slate-400">{t(lang,'qSubtitle')}</div>
            <span className={`text-xs px-2 py-0.5 rounded border ${engineMode === 'gemini-live' ? 'border-emerald-600 text-emerald-300' : 'border-amber-600 text-amber-300'}`}>{engineMode === 'gemini-live' ? 'AI: Gemini Live' : 'AI: On-Device · No Data Egress'}</span>
          </div>
        </div>
        <GoldenHourBanner compact incidentTime={form.incident_time} lang={lang} />
        <div className="flex gap-2 flex-wrap">
          <select value={lang} onChange={e=>setLang(e.target.value)} className="bg-slate-900 border border-slate-700 rounded text-xs px-2 py-1">
            {LANGS.map(l => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
          <button onClick={() => setVoiceMode(v => !v)} aria-label="Toggle voice readout" aria-pressed={voiceMode} className="px-2 py-1 text-xs border border-slate-600 rounded">{voiceMode ? <VolumeX size={14}/> : <Volume2 size={14}/>}</button>
          <button onClick={toggleMic} aria-label="Toggle microphone" aria-pressed={listening} className={`px-2 py-1 text-xs border rounded ${listening ? 'bg-red-600 text-white animate-pulse' : 'border-slate-600'}`}>{listening ? <MicOff size={14}/> : <Mic size={14}/>}</button>
          <button onClick={() => setA11y(toggleA11y(a11y))} aria-label="Accessibility Mode: High-Contrast and Large Text" aria-pressed={a11y} className={`px-2 py-1 text-xs border rounded flex items-center gap-1 ${a11y ? 'bg-amber-300 text-black border-amber-200 font-bold' : 'border-slate-600'}`}><Type size={14}/> A+</button>
          <button onClick={() => fileRef.current?.click()} aria-label="Add file" className="px-2 py-1 text-xs border border-slate-600 rounded flex items-center gap-1"><Paperclip size={14}/> {t(lang,'addFile')}</button>
          <input ref={fileRef} type="file" multiple aria-label="Attach file to Q-Sahayak" className="hidden" onChange={handleFiles} />
        </div>
      </div>

      {attachedFiles.length > 0 && (
        <div className="mb-2 flex gap-2 flex-wrap">
          {attachedFiles.map((f,i) => <span key={i} className="text-xs px-2 py-1 bg-slate-700 rounded">{f.name} ({Math.round(f.size/1024)}KB)</span>)}
        </div>
      )}

      <div ref={listRef} className="flex-1 overflow-y-auto space-y-2 mb-3 min-h-[200px] max-h-[46vh]">
        {chat.map((m,i) => (
          <div key={i} className={`p-2 rounded text-sm flex gap-2 min-w-0 ${m.role==='assistant' ? 'bg-slate-700' : 'bg-emerald-900'}`}>
            {m.role === 'assistant' && <Bot size={14} className="text-cyan mt-0.5 shrink-0" />}
            <div className="flex-1 min-w-0 break-words">
              {m.text}
              {m.role === 'assistant' && <button onClick={() => speak(m.text)} aria-label="Read message aloud" className="ml-2 text-xs text-emerald-300"><Volume2 size={12}/></button>}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <div className="flex gap-2 mb-2 flex-wrap">
        {quickReplies.map(q => (
          <button key={q} onClick={() => send(q)} className="px-2 py-1 text-xs border border-slate-600 rounded hover:bg-slate-700">{q}</button>
        ))}
      </div>
      <div className="flex gap-2">
        <input value={input} onChange={e=>setInput(e.target.value)} onKeyDown={e=> e.key==='Enter' && send()} className="flex-1 bg-slate-900 border border-slate-700 rounded px-3 py-2 text-sm" aria-label="Message Q-Sahayak" placeholder="Talk to Q-Sahayak..." />
        <button onClick={() => send()} className="px-3 py-2 bg-emerald-600 text-white rounded">{t(lang,'send')}</button>
      </div>
    </div>
  )
}
