'use client'

/**
 * Table primitive. It keeps the header style and the row borders equal on every
 * screen and lets a wide table scroll inside its own card, not the page.
 * @param {Object} props
 * @param {string[]} props.columns
 * @param {React.ReactNode} props.children
 * @param {string} [props.caption]
 * @param {string} [props.className]
 */
export default function Table({ columns, caption, className = '', children }) {
  return (
    <div className={`overflow-x-auto ${className}`}>
      <table className="w-full text-xs">
        {caption && <caption className="text-left text-slate-400 pb-1">{caption}</caption>}
        <thead>
          <tr className="text-slate-400 text-left">
            {columns.map(column => <th key={column} scope="col" className="py-1 pr-2 font-medium whitespace-nowrap">{column}</th>)}
          </tr>
        </thead>
        <tbody className="[&>tr>td]:py-1 [&>tr>td]:pr-2 [&>tr]:border-t [&>tr]:border-edge">
          {children}
        </tbody>
      </table>
    </div>
  )
}
