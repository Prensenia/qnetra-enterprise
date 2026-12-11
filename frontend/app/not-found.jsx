export default function NotFound() {
  return (
    <div className="min-h-[60vh] flex flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="text-2xl font-bold text-cyan">Page not found</h1>
      <p className="text-sm text-slate-300 max-w-md">
        This address does not match a screen in Q-Netra. A case link needs the full case
        number, for example CP-CYBER-2026-001.
      </p>
      <a href="/officer/dashboard" className="px-3 py-1.5 bg-cyan text-black rounded text-sm font-semibold">
        Back to the command dashboard
      </a>
    </div>
  )
}
