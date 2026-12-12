'use client'

/**
 * Polite live region for the golden-hour clock. It lives in its own file, away
 * from the one-second timer, so a screen reader hears a sentence only when the
 * urgency band changes rather than every tick.
 * @param {{ text: string }} props
 */
export default function GoldenHourAnnouncement({ text }) {
  return (
    <div className="sr-only" aria-live="polite" aria-atomic="true">
      {text}
    </div>
  )
}
