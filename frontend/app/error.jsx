'use client'

/** @param {{ error: Error & { digest?: string }, reset: () => void }} props */
export default function Error({ error, reset }) {
  // A render error must show the cause and a way back, not a blank page. The
  // message is the server's or the client's own; it is never replaced by demo data.
  return (
    <div className="min-h-[60vh] flex flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="text-2xl font-bold text-red-400">This screen stopped</h1>
      <p className="text-sm text-slate-300 max-w-lg break-words">{String(error?.message || error || 'Unknown error')}</p>
      <div className="flex gap-2">
        <button onClick={reset} className="px-3 py-1.5 bg-cyan text-black rounded text-sm font-semibold">Try again</button>
        <a href="/officer/dashboard" className="px-3 py-1.5 border border-edge rounded text-sm">Command dashboard</a>
      </div>
    </div>
  )
}
