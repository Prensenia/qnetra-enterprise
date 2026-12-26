'use client'
import { useDemoMode } from '../context/DemoModeContext'

/**
 * Global sandbox label and statutory footer. The label sits at the bottom left,
 * clear of the header's A+ contrast control at 390 px.
 */
export default function DemoOverlay() {
  const { isDemoMode } = useDemoMode()
  return (
    <>
      {isDemoMode && (
        <div className="fixed bottom-24 left-2 pointer-events-none z-[9999] select-none text-xs tracking-widest px-2 py-1 rounded border border-slate-500 bg-slate-900/95 text-slate-200 max-w-[70vw] truncate">
          SANDBOX DATASET
        </div>
      )}
      <footer className="fixed bottom-0 left-0 right-0 pointer-events-none z-[9998] text-center text-sm leading-5 text-slate-200 bg-obsidian border-t border-slate-600 py-2 px-3">
        This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.
      </footer>
    </>
  )
}
