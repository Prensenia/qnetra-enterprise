'use client'

// One banner for a failed request, with the retry that re-runs it. A screen that
// cannot reach the server shows this and no stand-in record.
/** @param {{ title?: string, message?: string, onRetry?: (() => void) | null, retrying?: boolean }} props */
export default function ErrorBanner({ title = 'Request failed', message = '', onRetry = null, retrying = false }) {
  return (
    <div role="alert" className="border border-red-700 bg-red-950/60 rounded p-3 space-y-2 text-sm text-red-200">
      <div className="font-semibold">{title}</div>
      {message && <div className="text-xs break-words">{String(message).slice(0, 220)}</div>}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          className="px-3 py-1 bg-red-600 text-white rounded text-xs font-semibold disabled:opacity-60"
        >
          {retrying ? 'Retrying…' : 'Retry'}
        </button>
      )}
    </div>
  )
}
