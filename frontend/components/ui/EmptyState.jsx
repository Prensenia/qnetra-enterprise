'use client'

/**
 * EmptyState primitive. It says why the area is empty and, when there is a next
 * step, gives one button for it instead of a blank panel.
 * @param {Object} props
 * @param {string} props.title
 * @param {string} [props.message]
 * @param {React.ReactNode} [props.action]
 */
export default function EmptyState({ title, message, action }) {
  return (
    <div className="border border-dashed border-edge rounded p-4 text-sm text-slate-300 space-y-2">
      <div className="font-semibold">{title}</div>
      {message && <div className="text-xs text-slate-400">{message}</div>}
      {action}
    </div>
  )
}
