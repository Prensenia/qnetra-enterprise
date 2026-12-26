'use client'
import { useEffect, useState } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { Shield, LogOut, Type } from 'lucide-react'
import Link from 'next/link'
import { A11Y_EVENT, readA11y, toggleA11y } from '../lib/a11y'
import { t } from '../lib/translations'
import { clearSession } from '../lib/session'

/** @param {{ children: import('react').ReactNode }} props */
export default function CitizenShell({ children }) {
  const pathname = usePathname()
  const router = useRouter()
  const [a11y, setA11y] = useState(false)
  const [lang, setLang] = useState('en')

  useEffect(() => {
    // Tailwind sizes are rem-based, so the 115% "large text" scale has to live on
    // the root element to reach every label. Reset it when the citizen shell
    // unmounts so the officer workbench keeps its design width.
    /** @param {boolean} on */
    const applyScale = on => { document.documentElement.style.fontSize = on ? '115%' : '' }
    const initial = readA11y()
    setA11y(initial)
    applyScale(initial)
    /** @param {Event} e */
    const onChange = (e) => {
      const on = Boolean(/** @type {CustomEvent} */ (e).detail?.on)
      setA11y(on)
      applyScale(on)
    }
    window.addEventListener(A11Y_EVENT, onChange)
    return () => {
      window.removeEventListener(A11Y_EVENT, onChange)
      document.documentElement.style.fontSize = ''
    }
  }, [])

  // The header sits outside the helpdesk page, so it follows the language the
  // picker persists and the event it fires on every change.
  useEffect(() => {
    const read = () => {
      try { setLang(localStorage.getItem('qnetra_lang') || 'en') } catch {}
    }
    read()
    window.addEventListener('qnetra-lang', read)
    return () => window.removeEventListener('qnetra-lang', read)
  }, [])

  function logout() {
    clearSession()
    router.push('/login')
  }

  return (
    <div className={`min-h-screen bg-slate-900 text-slate-100 ${a11y ? 'a11y-boost' : ''}`}>
      <header className="bg-slate-800 border-b border-slate-700 p-3 sm:p-4 flex justify-between items-center flex-wrap gap-3">
        <div className="flex items-center gap-2">
          <Shield className="text-emerald-400" />
          <span className="font-bold text-emerald-400">Q-Netra Citizen Helpdesk</span>
        </div>
        <nav className="flex flex-wrap gap-x-4 gap-y-2 text-sm items-center">
          <Link href="/citizen/helpdesk" className={pathname==='/citizen/helpdesk'?'text-emerald-400':'text-slate-300'}>{t(lang, 'navHelpdesk')}</Link>
          <Link href="/citizen/my-cases" className={pathname==='/citizen/my-cases'?'text-emerald-400':'text-slate-300'}>{t(lang, 'navCases')}</Link>
          <button
            onClick={() => setA11y(toggleA11y(a11y))}
            aria-pressed={a11y}
            aria-label="Accessibility Mode: High-Contrast and Large Text"
            className={`flex items-center gap-1 px-2 py-1 rounded border text-xs ${a11y ? 'bg-amber-300 text-black border-amber-200 font-bold' : 'border-slate-600 text-slate-300'}`}
          >
            <Type size={14} /> A+ High-Contrast
          </button>
          <button onClick={logout} aria-label="Sign out" className="text-slate-300 hover:text-white"><LogOut size={16} /></button>
        </nav>
      </header>
      <main id="main-content" className="p-3 pb-24 sm:p-6 sm:pb-24">{children}</main>
    </div>
  )
}
