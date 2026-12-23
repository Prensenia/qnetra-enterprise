'use client'
import { createContext, useContext, useEffect, useState } from 'react'
import { sessionGet } from '../lib/session'

const DemoModeContext = createContext(
  /** @type {{ isDemoMode: boolean, setIsDemoMode: import('react').Dispatch<import('react').SetStateAction<boolean>> }} */ ({ isDemoMode: false, setIsDemoMode: () => {} })
)

/** @param {{ children: import('react').ReactNode }} props */
export function DemoModeProvider({ children }) {
  // Starts from the tab's saved demo flag. The login page sets it when the user
  // picks DEMO mode; it also turns on when a real API call finds the backend
  // unreachable, and off on the first successful API response.
  const [isDemoMode, setIsDemoMode] = useState(() => typeof window !== 'undefined' && sessionGet('qnetra_demo_mode') === '1')

  useEffect(() => {
    const goLive = () => setIsDemoMode(false)
    const goDown = () => setIsDemoMode(true)
    window.addEventListener('qnetra:backend-live', goLive)
    window.addEventListener('qnetra:backend-unreachable', goDown)
    return () => {
      window.removeEventListener('qnetra:backend-live', goLive)
      window.removeEventListener('qnetra:backend-unreachable', goDown)
    }
  }, [])

  return <DemoModeContext.Provider value={{ isDemoMode, setIsDemoMode }}>{children}</DemoModeContext.Provider>
}

/** @returns {{ isDemoMode: boolean, setIsDemoMode: import('react').Dispatch<import('react').SetStateAction<boolean>> }} */
export function useDemoMode() { return useContext(DemoModeContext) }
