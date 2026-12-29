'use client'
import { useEffect, useState } from 'react'
import { PhoneCall, TimerReset } from 'lucide-react'
import { t } from '../lib/translations'
import GoldenHourAnnouncement from './GoldenHourAnnouncement'

const GOLDEN_HOUR_SECONDS = 2 * 60 * 60

/** Formats seconds as hh:mm:ss for the visual clock. */
/** @param {number} total */
function format(total) {
  const s = Math.max(0, total)
  const hh = String(Math.floor(s / 3600)).padStart(2, '0')
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0')
  const ss = String(s % 60).padStart(2, '0')
  return `${hh}:${mm}:${ss}`
}

/**
 * Golden-Hour reminder: the first two hours after a cyber-fraud debit are when
 * calling 1930 / CFCFRMS matters most. 1930 / CFCFRMS already routes a first-hop
 * hold to bank nodal officers; this banner only reminds the user to call. The
 * clock ticks every second, but the polite live region speaks only when the
 * urgency band changes, so a screen reader is not interrupted sixty times a minute.
 */
/** @param {{ compact?: boolean, incidentTime?: string, lang?: string }} props */
export default function GoldenHourBanner({ compact = false, incidentTime = '', lang = 'en' }) {
  const [left, setLeft] = useState(GOLDEN_HOUR_SECONDS)

  useEffect(() => {
    const started = incidentTime ? new Date(incidentTime).getTime() : NaN
    const base = Number.isFinite(started) ? Math.min(Date.now(), started) : Date.now()
    const tick = () => {
      const elapsed = Math.floor((Date.now() - base) / 1000)
      setLeft(Math.max(0, GOLDEN_HOUR_SECONDS - (Number.isFinite(elapsed) ? elapsed : 0)))
    }
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [incidentTime])

  const expired = left <= 0
  const tone = expired
    ? 'border-red-700 bg-red-950 text-red-200'
    : left < 30 * 60
      ? 'border-amber-600 bg-amber-950 text-amber-100'
      : 'border-emerald-700 bg-emerald-950 text-emerald-100'

  // One stable sentence per urgency band. The seconds change every tick; this
  // text changes at most twice in the window, so it is safe inside aria-live.
  const band = expired ? 'closed' : left < 5 * 60 ? 'five' : left < 30 * 60 ? 'thirty' : 'open'
  const announcement = band === 'closed'
    ? t(lang, 'freezeClosed')
    : band === 'five'
      ? 'Less than 5 minutes remain in the golden hour. Call 1930 now.'
      : band === 'thirty'
        ? 'Less than 30 minutes remain in the golden hour. Call 1930 now.'
        : t(lang, 'freezeRemaining')

  if (compact) {
    return (
      <div className={`flex items-center gap-2 px-2 py-1 rounded border text-xs ${tone}`}>
        <TimerReset size={12} aria-hidden="true" />
        <span className="font-mono font-bold" aria-hidden="true">{format(left)}</span>
        <GoldenHourAnnouncement text={announcement} />
        <a href="tel:1930" className="underline font-bold">1930</a>
        <span>NCRP</span>
      </div>
    )
  }

  return (
    <div className={`rounded-xl border p-3 flex items-center justify-between flex-wrap gap-3 ${tone}`}>
      <div className="flex items-center gap-3">
        <TimerReset size={22} aria-hidden="true" />
        <div>
          <div className="text-xs uppercase tracking-widest opacity-80">{t(lang, 'freezeWindow')}</div>
          <div className="font-mono text-2xl font-bold" aria-hidden="true">{format(left)}</div>
          <GoldenHourAnnouncement text={announcement} />
          <div className="text-xs opacity-80" aria-hidden="true">
            {expired ? t(lang, 'freezeClosed') : t(lang, 'freezeRemaining')}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <a href="tel:1930" className="px-3 py-2 bg-red-600 text-white rounded text-sm font-bold flex items-center gap-2">
          <PhoneCall size={14} aria-hidden="true" /> {t(lang, 'quickDial')}
        </a>
        <a href="https://cybercrime.gov.in" target="_blank" rel="noreferrer" className="px-3 py-2 border border-current rounded text-sm">
          cybercrime.gov.in
        </a>
      </div>
      <p className="text-xs opacity-90 w-full">
        1930 / CFCFRMS already routes a first-hop hold to bank nodal officers. Q-Netra locks the evidence and drafts the bank notice in this hour.
      </p>
    </div>
  )
}
