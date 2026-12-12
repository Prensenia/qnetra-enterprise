'use client'

/**
 * Field primitive. It always draws a real <label for> and keeps the error text
 * next to the control, so every input has an accessible name and a reason when
 * it is rejected.
 * @param {Object} props
 * @param {string} props.id
 * @param {string} [props.label]
 * @param {string} [props.hint]
 * @param {string} [props.error]
 * @param {boolean} [props.required]
 * @param {string} [props.className]
 * @param {React.ReactNode} props.children
 */
export default function Field({ id, label, hint, error, required = false, className = '', children }) {
  return (
    <div className={`space-y-1 ${className}`}>
      {label && (
        <label htmlFor={id} className="block text-xs text-slate-400">
          {label}{required && <span className="text-critical" aria-hidden="true"> *</span>}
        </label>
      )}
      {children}
      {hint && !error && <div id={`${id}-hint`} className="text-[11px] text-slate-400">{hint}</div>}
      {error && <div id={`${id}-error`} role="alert" className="text-[11px] text-red-400">{error}</div>}
    </div>
  )
}
