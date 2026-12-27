'use client'

/**
 * Button primitive. One component keeps the focus ring, the disabled look and
 * the touch height the same on every screen.
 * @param {Object} props
 * @param {'primary'|'secondary'|'ghost'} [props.variant]
 * @param {'button'|'submit'} [props.type]
 * @param {boolean} [props.disabled]
 * @param {() => void} [props.onClick]
 * @param {string} [props.className]
 * @param {string} [props.title]
 * @param {string} [props.id]
 * @param {React.ReactNode} props.children
 */
export default function Button({ variant = 'primary', type = 'button', disabled = false, onClick, className = '', title, id, children }) {
  const base = 'inline-flex items-center justify-center gap-2 rounded px-3 py-1.5 text-sm min-h-[36px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan disabled:opacity-50 disabled:cursor-not-allowed'
  const tone = variant === 'primary'
    ? 'bg-cyan text-black font-semibold'
    : variant === 'ghost'
      ? 'text-cyan underline bg-transparent'
      : 'bg-panel border border-edge text-slate-200'
  return (
    <button id={id} type={type} onClick={onClick} disabled={disabled} title={title} className={`${base} ${tone} ${className}`}>
      {children}
    </button>
  )
}
