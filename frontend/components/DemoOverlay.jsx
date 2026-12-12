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
        <div className="fixed bottom-9 left-2 pointer-events-none z-[9999] select-none text-[9px] tracking-widest px-2 py-0.5 rounded border border-slate-600 bg-slate-900/90 text-slate-300 max-w-[70vw] truncate">
          SANDBOX DATASET
        </div>
      )}
      <footer className="fixed bottom-0 left-0 right-0 pointer-events-none z-[9998] text-center text-[10px] leading-4 text-slate-300 bg-[#080d19]/95 border-t border-edge py-1 px-2">
        This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023.
      </footer>
    </>
  )
}
