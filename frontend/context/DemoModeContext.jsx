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
  const [isDemoMode, setIsDemoMode] = useState(false)

  useEffect(() => {
    // Read the tab flag after hydration so the footer renders the same HTML on
    // the server and client before the saved demo state is known.
    setIsDemoMode(sessionGet('qnetra_demo_mode') === '1')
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
