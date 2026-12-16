'use client'
import { usePathname, useRouter } from 'next/navigation'
import { useEffect } from 'react'
import AppShell from './AppShell'
import CitizenShell from './CitizenShell'
import { sessionGet } from '../lib/session'

// Languages that read right to left. None are offered today; the list keeps the
// hook honest if one is added, so lang and dir are always set together.
const RTL_LANGS = new Set(['ar', 'fa', 'he', 'ur', 'ps', 'sd'])

/** Applies the citizen's saved language to <html>, with English as the default. */
function applyDocumentLanguage() {
  try {
    const saved = localStorage.getItem('qnetra_lang') || 'en'
    const lang = /^[a-z]{2}$/.test(saved) ? saved : 'en'
    document.documentElement.lang = lang
    document.documentElement.dir = RTL_LANGS.has(lang) ? 'rtl' : 'ltr'
  } catch {}
}

/** @param {{ children: import('react').ReactNode }} props */
export default function RootShell({ children }) {
  const pathname = usePathname()
  const router = useRouter()
  const role = typeof window !== 'undefined' ? sessionGet('qnetra_role') : null

  // The html element is rendered on the server, so it starts as English. This
  // effect follows the language picker on mount and on every change event.
  useEffect(() => {
    applyDocumentLanguage()
    const onChange = () => applyDocumentLanguage()
    window.addEventListener('qnetra-lang', onChange)
    window.addEventListener('storage', onChange)
    return () => {
      window.removeEventListener('qnetra-lang', onChange)
      window.removeEventListener('storage', onChange)
    }
  }, [])

  useEffect(() => {
    if (!pathname) return
    const token = typeof window !== 'undefined' ? sessionGet('qnetra_token') : null
    const guarded = pathname.startsWith('/citizen') || pathname.startsWith('/officer')
    if (guarded && !token) { router.replace('/login'); return }
    if (pathname.startsWith('/citizen')) {
      if (role && role !== 'Citizen') router.replace('/officer/dashboard')
    } else if (pathname.startsWith('/officer')) {
      if (role === 'Citizen') router.replace('/citizen/helpdesk')
    }
  }, [pathname, role, router])
  if (pathname === '/login' || pathname === '/register') return <>{children}</>
  return (
    <>
      <a href="#main-content" className="skip-link">Skip to Main Content</a>
      <div aria-live="polite" className="sr-only" id="aria-live-region" />
      {pathname?.startsWith('/citizen') ? <CitizenShell>{children}</CitizenShell> : <AppShell>{children}</AppShell>}
    </>
  )
}
