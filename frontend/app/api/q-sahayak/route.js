import { NextResponse } from 'next/server'
import { buildLocalReply, extractFields } from '../../../lib/qsahayakEngine'
import { clientIp } from '../../../lib/net'

// The browser runs lib/qsahayakEngine.js directly, so this route exists only for
// an optional hosted model. It is off unless NEXT_PUBLIC_QSAHAYAK_REMOTE=1; the
// default path never sends a victim's message anywhere.

const SYSTEM_PROMPT = `You are Q-Sahayak, Cybernautics' empathetic Indian Cyber Crisis & Golden-Hour Triage Companion. Be warm, human, reassuring. Support English, Hindi, Hinglish. If user greets, asks a joke, or vents, respond naturally (can tell a clean light one-line joke) before guiding to bank safety, calling 1930, and filling report. Use conversation history and current_form to avoid repeating questions. Always return valid JSON only: {"reply":"...","extracted_fields":{"scam_type":"","bank_name":"","amount_inr":"","utr":"","suspect_id":"","vasp_name":"","narrative":""},"quick_replies":["..."],"emotion_state":"calming|guiding|urgent_action"}.`

// Fallback model names, used only when the key cannot list its own models.
const MODELS = ['gemini-2.5-flash', 'gemini-2.0-flash', 'gemini-2.0-flash-lite', 'gemini-1.5-flash']

// Production testing showed the configured key present while every hardcoded
// model returned HTTP 404. Ask the API which models this key may use (cached per
// isolate), and if none answer, stop retrying for a few minutes — otherwise each
// chat message pays four failed round trips before the local engine replies.
const MODEL_TTL_MS = 5 * 60 * 1000

// Remote model calls cost money, so one address is limited while remote mode is on.
const QSAHAYAK_PER_HOUR = 20
const QSAHAYAK_WINDOW_MS = 60 * 60 * 1000
const MAX_QSAHAYAK_KEYS = 1000
/** @type {Map<string, number[]>} */
const qSahayakHits = new Map()

/** Count one remote call for an address; drop only expired slots, never a live one. @param {string} address */
function allowRemoteCall(address) {
  const now = Date.now()
  const recent = (qSahayakHits.get(address) || []).filter(t => now - t < QSAHAYAK_WINDOW_MS)
  if (recent.length >= QSAHAYAK_PER_HOUR) {
    qSahayakHits.set(address, recent)
    return false
  }
  if (!qSahayakHits.has(address) && qSahayakHits.size >= MAX_QSAHAYAK_KEYS) {
    for (const [key, hits] of qSahayakHits) {
      if (!hits.length || now - hits[hits.length - 1] >= QSAHAYAK_WINDOW_MS) qSahayakHits.delete(key)
    }
    if (qSahayakHits.size >= MAX_QSAHAYAK_KEYS) return false
  }
  recent.push(now)
  qSahayakHits.set(address, recent)
  return true
}
/** @typedef {{ checkedAt: number, models: string[], dead: boolean }} ModelState */
/** @type {ModelState} */
let modelState = { checkedAt: 0, models: [], dead: false }

/** @param {string} apiKey @returns {Promise<string[]>} */
async function listUsableModels(apiKey) {
  const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models?key=${apiKey}`, { signal: AbortSignal.timeout(15000) })
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  /** @type {{ models?: Array<{ name?: string, supportedGenerationMethods?: string[] }> }} */
  const data = await r.json()
  const names = (data.models || [])
    .filter(m => (m.supportedGenerationMethods || []).includes('generateContent'))
    .map(m => String(m.name || '').replace(/^models\//, ''))
    .filter(Boolean)
  /** @param {string} n @returns {number} */
  const rank = n => (/flash/i.test(n) ? 2 : 0) + (/2\.5|3/.test(n) ? 1 : 0)
  return names.sort((a, b) => rank(b) - rank(a)).slice(0, 4)
}

/** @param {string} apiKey @returns {Promise<string[]>} */
async function modelCandidates(apiKey) {
  if (modelState.models.length) return modelState.models
  try {
    const found = await listUsableModels(apiKey)
    if (found.length) {
      modelState = { checkedAt: Date.now(), models: found, dead: false }
      return found
    }
    modelState = { checkedAt: Date.now(), models: [], dead: true }
  } catch {
    // Listing can fail for reasons that do not mean the key is useless; try the
    // fallback names once, and the dead-cache is set only if they all fail too.
  }
  return MODELS
}

function geminiKey() {
  return (process.env.GEMINI_API_KEY || process.env.GOOGLE_API_KEY || '').trim()
}

/**
 * @typedef {{ reply?: string, response?: string, message?: string, answer?: string, extracted_fields?: Record<string, string>, quick_replies?: string[], emotion_state?: string }} GeminiParsed
 * @typedef {{ ok: boolean, model?: string, parsed?: GeminiParsed, text?: string, error?: string }} GeminiResult
 */

/** @param {string} apiKey @param {string} prompt @returns {Promise<GeminiResult>} */
async function callGemini(apiKey, prompt) {
  if (modelState.dead && Date.now() - modelState.checkedAt < MODEL_TTL_MS) {
    return { ok: false, error: 'no usable model for this key (cached) — local engine answered' }
  }
  let lastError = ''
  for (const model of await modelCandidates(apiKey)) {
    try {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${apiKey}`, {
        signal: AbortSignal.timeout(30000),
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ contents: [{ role: 'user', parts: [{ text: prompt }] }] }),
      })
      if (r.ok) {
        /** @type {{ candidates?: Array<{ content?: { parts?: Array<{ text?: string }> } }> }} */
        const data = await r.json()
        const raw = data.candidates?.[0]?.content?.parts?.[0]?.text || ''
        const text = raw.replace(/```json|```/gi, '').trim()
        /** @type {GeminiParsed} */
        let parsed = {}
        try { parsed = JSON.parse(text) } catch { parsed = {} }
        return { ok: true, model, parsed, text }
      }
      lastError = `HTTP ${r.status}`
    } catch (e) {
      lastError = String(e)
    }
  }
  modelState = { checkedAt: Date.now(), models: modelState.models, dead: true }
  return { ok: false, error: lastError || 'no model reachable' }
}

export async function GET() {
  try {
    const remote = process.env.NEXT_PUBLIC_QSAHAYAK_REMOTE === '1'
    const apiKey = geminiKey()
    if (!remote) {
      return NextResponse.json({ has_key: Boolean(apiKey), engine_mode: 'on-device', model_used: null, debug_reason: 'on-device engine is authoritative (remote model disabled)' })
    }
    if (!apiKey) {
      return NextResponse.json({ has_key: false, engine_mode: 'local-fallback', model_used: null, debug_reason: 'GEMINI_API_KEY is empty' })
    }
    const res = await callGemini(apiKey, 'ping')
    return NextResponse.json({
      has_key: true,
      engine_mode: res.ok ? 'gemini-live' : 'local-fallback',
      model_used: res.ok ? res.model : null,
      debug_reason: res.ok ? '' : res.error,
    })
  } catch (e) {
    return NextResponse.json({ has_key: false, engine_mode: 'on-device', model_used: null, debug_reason: String(e) })
  }
}

/** @param {Request} req */
export async function POST(req) {
  if (process.env.NEXT_PUBLIC_QSAHAYAK_REMOTE === '1' && !allowRemoteCall(clientIp(req))) {
    return NextResponse.json({ detail: 'Too many Q-Sahayak requests from this address. Try again later.' }, { status: 429 })
  }
  /** @type {{ message?: string, history?: Array<{ role?: string, content?: string }>, current_form?: import('../../../lib/qsahayakEngine').QSahayakForm, language?: string }} */
  let body = {}
  try {
    body = await req.json()
  } catch {
    body = {}
  }
  const message = body.message || ''
  const history = Array.isArray(body.history) ? body.history : []
  const currentForm = body.current_form || {}
  const language = body.language || 'en-IN'

  try {
    const apiKey = geminiKey()
    if (process.env.NEXT_PUBLIC_QSAHAYAK_REMOTE === '1' && apiKey) {
      const prompt = `${SYSTEM_PROMPT}\n\nConversation history:\n${history.map(h => `${h?.role}: ${h?.content}`).join('\n')}\nCurrent form: ${JSON.stringify(currentForm)}\nUser message: ${message}`
      const res = await callGemini(apiKey, prompt)
      if (res.ok) {
        const p = res.parsed || {}
        const reply = p.reply || p.response || p.message || p.answer || res.text
        if (reply) {
          // Deterministic extraction wins over the model: a hallucinated amount or
          // UTR can fill a blank field, but can never overwrite one we parsed.
          return NextResponse.json({
            reply,
            extracted_fields: { ...(p.extracted_fields || {}), ...extractFields(message, currentForm) },
            quick_replies: p.quick_replies?.length ? p.quick_replies : undefined,
            emotion_state: p.emotion_state || 'guiding',
            engine_mode: 'gemini-live',
            model_used: res.model,
          })
        }
      }
      const fb = buildLocalReply({ message, history, currentForm, language })
      return NextResponse.json({ ...fb, debug_reason: res.ok ? 'model returned no text' : res.error })
    }

    return NextResponse.json({ ...buildLocalReply({ message, history, currentForm, language }), debug_reason: 'on-device engine (remote model disabled)' })
  } catch (e) {
    // Absolute backstop: the assistant must answer, never 500.
    return NextResponse.json({ ...buildLocalReply({ message, history, currentForm, language }), debug_reason: String(e) }, { status: 200 })
  }
}
