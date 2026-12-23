'use client'
import { createContext, useContext, useEffect, useState } from 'react'
import { demoLoginEnabled } from '../lib/api'

const DemoModeContext = createContext(
  /** @type {{ isDemoMode: boolean, setIsDemoMode: import('react').Dispatch<import('react').SetStateAction<boolean>> }} */ ({ isDemoMode: false, setIsDemoMode: () => {} })
)

/** @param {{ children: import('react').ReactNode }} props */
export function DemoModeProvider({ children }) {
  // Starts false so a live page never carries a "sandbox" label before anything
  // is known. The label turns on only when the server says demo sign-in is on
  // (a real sandbox deployment) or a real API call finds the backend unreachable,
  // and turns off again on the first successful API response.
  const [isDemoMode, setIsDemoMode] = useState(false)

  useEffect(() => {
    let cancelled = false
    demoLoginEnabled().then(enabled => { if (!cancelled && enabled) setIsDemoMode(true) })
    const goLive = () => setIsDemoMode(false)
    const goDown = () => setIsDemoMode(true)
    window.addEventListener('qnetra:backend-live', goLive)
    window.addEventListener('qnetra:backend-unreachable', goDown)
    return () => {
      cancelled = true
      window.removeEventListener('qnetra:backend-live', goLive)
      window.removeEventListener('qnetra:backend-unreachable', goDown)
    }
  }, [])

  return <DemoModeContext.Provider value={{ isDemoMode, setIsDemoMode }}>{children}</DemoModeContext.Provider>
}

/** @returns {{ isDemoMode: boolean, setIsDemoMode: import('react').Dispatch<import('react').SetStateAction<boolean>> }} */
export function useDemoMode() { return useContext(DemoModeContext) }
