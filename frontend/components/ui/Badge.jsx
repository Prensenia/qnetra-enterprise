'use client'

/**
 * Badge primitive for a short state word. Colour carries a second meaning, so
 * the word itself is always present for a screen reader.
 * @param {Object} props
 * @param {'ok'|'warn'|'danger'|'info'|'neutral'} [props.tone]
 * @param {string} [props.className]
 * @param {React.ReactNode} props.children
 */
export default function Badge({ tone = 'neutral', className = '', children }) {
  const tones = {
    ok: 'bg-emerald-900/50 text-emerald-300 border-emerald-700',
    warn: 'bg-amber-900/50 text-amber-200 border-amber-700',
    danger: 'bg-red-950/60 text-red-300 border-red-700',
    info: 'bg-cyan/10 text-cyan border-cyan/40',
    neutral: 'bg-panel text-slate-300 border-edge',
  }
  return (
    <span className={`inline-block max-w-full break-words px-1.5 py-0.5 rounded border text-xs leading-4 ${tones[tone]} ${className}`}>
      {children}
    </span>
  )
}
