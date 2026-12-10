'use client'
import { createContext, useContext, useEffect, useState } from 'react'

const DemoModeContext = createContext({ isDemoMode: true, setIsDemoMode: () => {} })

export function DemoModeProvider({ children }) {
  // Starts true because nothing has been proven yet. The first successful API
  // response clears it, so a live build never carries a "sandbox" label and a
  // demo build never hides the label after one failed call.
  const [isDemoMode, setIsDemoMode] = useState(true)

  useEffect(() => {
    const goLive = () => setIsDemoMode(false)
    window.addEventListener('qnetra:backend-live', goLive)
    return () => window.removeEventListener('qnetra:backend-live', goLive)
  }, [])

  return <DemoModeContext.Provider value={{ isDemoMode, setIsDemoMode }}>{children}</DemoModeContext.Provider>
}

export function useDemoMode() { return useContext(DemoModeContext) }
