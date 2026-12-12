'use client'

/**
 * Card primitive. The same border, radius and padding everywhere, so a screen
 * gets structure from one place instead of repeating the classes.
 * @param {Object} props
 * @param {React.ReactNode} [props.title]
 * @param {React.ReactNode} [props.actions]
 * @param {string} [props.className]
 * @param {React.ReactNode} props.children
 */
export default function Card({ title, actions, className = '', children }) {
  return (
    <section className={`bg-panel border border-edge rounded p-3 min-w-0 ${className}`}>
      {(title || actions) && (
        <div className="flex items-start justify-between gap-2 mb-2 flex-wrap">
          {title && <h2 className="text-sm font-bold text-cyan break-words">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}
