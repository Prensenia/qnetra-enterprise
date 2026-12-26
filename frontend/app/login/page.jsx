'use client'
import { useEffect, useState } from 'react'
import { api, demoLogin, demoLoginEnabled, isBackendUnreachable, LOGIN_TIMEOUT_MS } from '../../lib/api'
import { useRouter } from 'next/navigation'
import { toast } from 'sonner'
import { sessionSet } from '../../lib/session'
import { Shield, Lock, User } from 'lucide-react'
import { useDemoMode } from '../../context/DemoModeContext'

export default function LoginPage() {
  const router = useRouter()
  const [briefOpen, setBriefOpen] = useState(false)
  const [districts, setDistricts] = useState(5)
  const [vasps, setVasps] = useState(10)
  const arr = districts * 500000 + vasps * 200000
  const timeSaved = districts * 120
  const fundsProtected = districts * 10000000
  const [portal, setPortal] = useState('citizen') // citizen | officer
  const [mode, setMode] = useState('login') // login | register
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [mobile, setMobile] = useState('')
  const [city, setCity] = useState('')
  const [badge, setBadge] = useState('')
  const [agency, setAgency] = useState('Cyber Cell Chandigarh')
  const [regEmail, setRegEmail] = useState('')
  const [regPassword, setRegPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [waking, setWaking] = useState(false)
  const { setIsDemoMode } = useDemoMode()
  // LIVE is the default. The switch reveals the demo block on this tab only.
  const [demoView, setDemoView] = useState(false)
  // Demo buttons show only when the server says demo sign-in is on; until the
  // answer arrives the block stays hidden so no dead control is on screen.
  const [demoEnabled, setDemoEnabled] = useState(/** @type {boolean | null} */ (null))

  useEffect(() => {
    let cancelled = false
    demoLoginEnabled().then(enabled => { if (!cancelled) setDemoEnabled(enabled) })
    return () => { cancelled = true }
  }, [])

  /** Toggle this login page between LIVE and DEMO mode. */
  function toggleDemoMode() {
    const next = !demoView
    setDemoView(next)
    setIsDemoMode(next)
    sessionSet('qnetra_demo_mode', next ? '1' : '')
    if (next) {
      // Keep the visible switch stable while the server confirms availability.
      demoLoginEnabled().then(enabled => setDemoEnabled(enabled))
    }
  }

  // Both dialogs close on Escape as well as their Close button, and the page
  // behind them stops scrolling.
  useEffect(() => {
    if (!briefOpen) return
    /** @param {KeyboardEvent} e */
    const onKey = e => { if (e.key === 'Escape') setBriefOpen(false) }
    window.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { window.removeEventListener('keydown', onKey); document.body.style.overflow = prev }
  }, [briefOpen])

  // Demo sign-in calls the server route, which holds the seeded passwords from
  // server environment variables; no password ships in the browser bundle. The
  // email is prefilled so the user can still type a password if demo login is off.
  /** @param {string} demoEmail @param {string} demoPortal */
  async function handleDemoLogin(demoEmail, demoPortal) {
    setEmail(demoEmail)
    setPortal(demoPortal)
    if (pending) return
    setPending(true)
    try {
      const res = await demoLogin(demoEmail)
      sessionSet('qnetra_demo_mode', '1')
      sessionSet('qnetra_token', res.access_token)
      sessionSet('qnetra_role', res.role)
      sessionSet('qnetra_user_email', res.email)
      sessionSet('qnetra_user', JSON.stringify({ email: res.email, role: res.role, name: res.name || '' }))
      toast.success('Signed in')
      if (res.role === 'Citizen') router.push('/citizen/helpdesk')
      else router.push('/officer/dashboard')
    } catch (err) {
      toast.error(String(err instanceof Error ? err.message : err).slice(0, 160) || 'Demo sign-in failed')
    } finally {
      setPending(false)
    }
  }

  // The backend exposes the login route under /api/v1/auth; try the bare
  // /api/auth path first (as documented), then the versioned one, and only
  // fall back to a demo session if the host is unreachable at all.
  /** @param {string} body */
  async function attemptLogin(body) {
    try {
      // No short timeout: a Render free-tier cold start is slow but alive, and
      // aborting it at the default budget showed it as unreachable.
      return await api('/api/auth/login', { method: 'POST', body, timeoutMs: LOGIN_TIMEOUT_MS })
    } catch (err) {
      if (isBackendUnreachable(err)) throw err
      // Both paths serve the same login route. Only a missing legacy path is
      // worth a retry: a wrong password (401), a lockout (429) or a validation
      // error would spend another attempt for nothing if it were sent twice.
      const status = /** @type {{ status?: number }} */ (err)?.status
      if (status && status !== 404 && status !== 405) throw err
      return api('/api/v1/auth/login', { method: 'POST', body, timeoutMs: LOGIN_TIMEOUT_MS })
    }
  }

  /** @param {import('react').FormEvent} e */
  async function login(e) {
    e.preventDefault()
    if (pending) return
    setPending(true)
    // A cold start can hold the request for up to a minute; say so after 4s.
    const wakeTimer = setTimeout(() => setWaking(true), 4000)
    try {
      const res = await attemptLogin(JSON.stringify({ email, password }))
      sessionSet('qnetra_demo_mode', '')
      sessionSet('qnetra_token', res.access_token)
      sessionSet('qnetra_role', res.role)
      sessionSet('qnetra_user_email', res.email)
      // The name travels with the session so a citizen complaint is filed under
      // the real complainant, not a hardcoded "Demo Citizen".
      sessionSet('qnetra_user', JSON.stringify({ email: res.email, role: res.role, name: res.name || '' }))
      toast.success('Signed in')
      if (res.role === 'Citizen') router.push('/citizen/helpdesk')
      else router.push('/officer/dashboard')
    } catch (err) {
      // No fake client session is minted: a real token can come only from the API.
      if (isBackendUnreachable(err)) {
        toast.error('Server not reachable. It may be starting — wait a moment and press Sign In again.')
        return
      }
      const info = /** @type {{ status?: number, message?: string }} */ (err)
      if (info.status === 429) {
        toast.error(String(info.message || 'Too many failed attempts. Try again shortly.').slice(0, 160))
        return
      }
      toast.error('Login failed — check the email and password')
    } finally {
      clearTimeout(wakeTimer)
      setWaking(false)
      setPending(false)
    }
  }

  /** @param {import('react').FormEvent} e */
  async function register(e) {
    e.preventDefault()
    // The API only ever creates Citizen accounts from a public form. Saying so is
    // better than collecting a badge number and then silently downgrading it.
    if (portal === 'officer') {
      toast.error('Staff accounts are created by an administrator. Use the demo officer sign-in.')
      return
    }
    try {
      const res = await api('/api/v1/auth/register', { method: 'POST', body: JSON.stringify({ name, email: regEmail, password: regPassword, role: 'Citizen', badge, agency, city, mobile }), timeoutMs: LOGIN_TIMEOUT_MS })
      sessionSet('qnetra_token', res.access_token)
      sessionSet('qnetra_role', res.role)
      sessionSet('qnetra_user_email', res.email)
      sessionSet('qnetra_user', JSON.stringify({ email: res.email, role: res.role, name, mobile, city }))
      toast.success('Registered')
      if (res.role === 'Citizen') router.push('/citizen/helpdesk')
      else router.push('/officer/dashboard')
    } catch (err) {
      let detail = String(err instanceof Error ? err.message : err || '').trim()
      try { detail = JSON.parse(detail).detail || detail } catch {}
      toast.error(detail ? `Registration failed — ${String(detail).slice(0, 120)}` : 'Registration failed')
    }
  }

  function demoCitizen() { handleDemoLogin('victim.demo@citizen.in', 'citizen') }
  function demoOfficer() { handleDemoLogin('demo.officer@demo.qnetra.in', 'officer') }
  function demoAuditor() { handleDemoLogin('demo.auditor@demo.qnetra.in', 'officer') }

  /** @type {Array<[string, string, string, string, import('react').Dispatch<import('react').SetStateAction<string>>]>} */
  const registrationFields = [
    ['register-name', 'Full name', 'Name', name, setName],
    ['register-mobile', 'Mobile number', 'Mobile', mobile, setMobile],
    ['register-city', 'City and state', 'City/State', city, setCity],
    ['register-email', 'Email address', 'Email', regEmail, setRegEmail],
  ]

  return (
    <div className="min-h-screen bg-obsidian flex flex-col items-center justify-center px-4 py-8 pb-24 sm:p-6 sm:pb-24">
      <div className="w-full max-w-6xl grid grid-cols-1 lg:grid-cols-2 gap-6 lg:gap-8 items-start">
        <div className="space-y-5">
          <div>
            <div className="text-xs tracking-widest text-cyan mb-2">CYBERNAUTICS // Q-NETRA</div>
            <h1 className="text-2xl sm:text-3xl font-bold text-white">Cyber fraud help and fund-flow tracing</h1>
            <p className="text-sm text-slate-300 leading-6 mt-3 max-w-xl">
              Report a fraud, preserve the evidence and follow your case. Authorised officers can review complaints and trace the money.
            </p>
          </div>
          <div className="space-y-3" role="group" aria-label="Choose your portal">
            <button aria-pressed={portal === 'citizen'} onClick={() => setPortal('citizen')} className={`w-full p-4 rounded-lg border text-left ${portal==='citizen' ? 'border-emerald-500 bg-emerald-950/40' : 'border-edge bg-panel hover:border-slate-500'}`}>
              <div className="font-bold text-emerald-300 flex items-center gap-2"><Shield size={18} /> I need help with cyber fraud</div>
              <div className="text-sm text-slate-300 mt-1">File a complaint, add evidence and track your case.</div>
            </button>
            <button aria-pressed={portal === 'officer'} onClick={() => { setPortal('officer'); setMode('login') }} className={`w-full p-4 rounded-lg border text-left ${portal==='officer' ? 'border-cyan bg-cyan/10' : 'border-edge bg-panel hover:border-slate-500'}`}>
              <div className="font-bold text-cyan flex items-center gap-2"><Lock size={18} /> I work in law enforcement or compliance</div>
              <div className="text-sm text-slate-300 mt-1">Review cases, trace funds and manage evidence.</div>
            </button>
          </div>
          <div className="border-l-2 border-slate-600 pl-4 text-sm text-slate-300 space-y-2">
            <h2 className="font-semibold text-slate-200">Built for Indian cybercrime workflows</h2>
            <ul className="list-disc pl-5 space-y-1">
              <li>Works alongside the I4C CFCFRMS complaint process.</li>
              <li>Designed to support FIU-IND and PMLA compliance workflows.</li>
              <li>Supports BNSS 2023 procedures; officer review and legal verification are still required.</li>
            </ul>
          </div>
        </div>

        <section className="bg-panel border border-edge rounded-xl p-4 sm:p-6" aria-labelledby="auth-heading">
          <div className="flex items-start justify-between gap-3 flex-wrap mb-4">
            <div>
              <h2 id="auth-heading" className="text-lg font-bold text-white">{mode === 'register' ? 'Create a citizen account' : portal === 'citizen' ? 'Citizen sign in' : 'Officer sign in'}</h2>
              <p className="text-xs text-slate-400 mt-1">{portal === 'citizen' ? 'Use your citizen account to continue.' : 'Staff accounts are issued by your administrator.'}</p>
            </div>
            {(demoEnabled === true || demoView) && (
              <button
                type="button"
                role="switch"
                aria-checked={demoView}
                aria-label="Toggle between LIVE and DEMO mode"
                onClick={toggleDemoMode}
                className={`px-3 py-1.5 rounded text-xs font-semibold border ${demoView ? 'border-amber-400 text-amber-200 bg-amber-950/40' : 'border-amber-600 text-amber-300 hover:bg-amber-950/40'}`}
              >
                {demoView ? 'Exit demo' : 'Use demo mode'}
              </button>
            )}
          </div>
          <div className="flex gap-2 mb-4 border-b border-edge pb-3">
            <button onClick={() => setMode('login')} aria-pressed={mode === 'login'} className={`px-3 py-1.5 rounded text-sm ${mode==='login' ? 'bg-cyan text-black font-semibold' : 'border border-edge text-slate-300'}`}>Sign In</button>
            {portal === 'citizen' && <button onClick={() => setMode('register')} aria-pressed={mode === 'register'} className={`px-3 py-1.5 rounded text-sm ${mode==='register' ? 'bg-cyan text-black font-semibold' : 'border border-edge text-slate-300'}`}>Create New Account</button>}
          </div>

          {demoView && demoEnabled === true && (
            <div className="mb-5 rounded-lg border border-amber-600 bg-amber-950/30 p-3">
              <div className="text-sm font-bold text-amber-200">Demo mode — sample data only</div>
              <p className="text-xs text-amber-100 mt-1 mb-3">For training and evaluation. Choose a server-provided demo role; demo accounts cannot make changes.</p>
              <div className="grid gap-2">
                <button onClick={demoCitizen} className="px-3 py-2 rounded text-sm text-left border border-emerald-500/70 text-emerald-300 hover:bg-emerald-950/60">Demo: Citizen (Victim)</button>
                <button onClick={demoOfficer} className="px-3 py-2 rounded text-sm text-left border border-cyan/60 text-cyan hover:bg-cyan/10">Demo: Officer</button>
                <button onClick={demoAuditor} className="px-3 py-2 rounded text-sm text-left border border-slate-500 text-slate-300 hover:border-cyan hover:text-cyan">Demo: Compliance Auditor</button>
              </div>
            </div>
          )}
          {demoView && demoEnabled === false && (
            <p className="mb-4 text-sm text-amber-300">Demo mode is off on this server. Use your account to sign in.</p>
          )}

          {mode === 'login' ? (
            <form onSubmit={login} className="space-y-3">
              <div>
                <label htmlFor="login-email" className="block text-xs text-slate-300 mb-1">Email address</label>
                <div className="relative">
                  <User className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={14} />
                  <input id="login-email" type="email" autoComplete="username" className="w-full bg-obsidian border border-edge rounded pl-9 pr-3 py-2.5" value={email} onChange={e=>setEmail(e.target.value)} placeholder="Email" />
                </div>
              </div>
              <div>
                <label htmlFor="login-password" className="block text-xs text-slate-300 mb-1">Password</label>
                <input id="login-password" autoComplete="current-password" className="w-full bg-obsidian border border-edge rounded px-3 py-2.5" type="password" value={password} onChange={e=>setPassword(e.target.value)} placeholder="Password" />
              </div>
              <button className="w-full px-3 py-2.5 bg-cyan text-black rounded font-semibold disabled:opacity-70" type="submit" disabled={pending} aria-busy={pending}>
                {waking ? 'Server is waking up…' : pending ? 'Signing in…' : 'Sign In'}
              </button>
              {waking && <p className="text-xs text-slate-300">The server is starting after a quiet period. This can take about a minute.</p>}
            </form>
          ) : (
            <form onSubmit={register} className="space-y-3">
              {registrationFields.map(([id, label, placeholder, value, setValue]) => (
                <div key={id}>
                  <label htmlFor={id} className="block text-xs text-slate-300 mb-1">{label}</label>
                  <input id={id} type={id === 'register-email' ? 'email' : 'text'} autoComplete={id === 'register-email' ? 'email' : 'off'} className="w-full bg-obsidian border border-edge rounded px-3 py-2.5" placeholder={placeholder} value={value} onChange={e=>setValue(e.target.value)} />
                </div>
              ))}
              <div>
                <label htmlFor="register-password" className="block text-xs text-slate-300 mb-1">Password</label>
                <input id="register-password" autoComplete="new-password" className="w-full bg-obsidian border border-edge rounded px-3 py-2.5" type="password" placeholder="Password" value={regPassword} onChange={e=>setRegPassword(e.target.value)} />
              </div>
              <button className="w-full px-3 py-2.5 bg-cyan text-black rounded font-semibold" type="submit">Create Account</button>
            </form>
          )}
        </section>
      </div>

      <div className="mt-6 text-center">
        <button onClick={() => setBriefOpen(true)} className="text-sm text-cyan underline">Policy and pilot brief</button>
      </div>

      {briefOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onClick={() => setBriefOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="VBYLD 2027 Policy and Revenue Brief" className="bg-panel border border-edge rounded-xl p-6 max-w-2xl w-full max-h-[85vh] overflow-y-auto" onClick={e=>e.stopPropagation()}>
            <h2 className="text-lg font-bold text-cyan mb-3">VBYLD 2027 Policy & Revenue Brief</h2>
            <div className="text-sm text-slate-300 space-y-3">
              <p><strong>NCRP–CFCFRMS Integration:</strong> Q-Netra bridges Layer-1 bank holds with FIU-IND VASP freezes under Section 94 read with Section 107 BNSS, 2023 and BSA Section 63.</p>
              <p><strong>National Impact:</strong> Cuts IO notice drafting from 4 hrs to 45 sec, supports 6 Indian languages + voice accessibility for Divyangjan/elderly, streamlines BNSS Sec 107 victim fund restoration.</p>
              <p><strong>B2G + B2B RegTech Model:</strong> State Cyber Cell SaaS + FIU-IND VASP Compliance Webhook API + Bank Mule-Velocity API (₹0 free citizen access).</p>
              <div className="border border-edge rounded p-3 space-y-2">
                <div className="text-xs font-bold text-cyan">B2G + B2B SaaS Revenue & Golden-Hour Recovery Simulator</div>
                <label htmlFor="districts-range" className="text-xs">Onboarded Police Districts: {districts}</label>
                <input id="districts-range" type="range" min="1" max="50" value={districts} onChange={e=>setDistricts(Number(e.target.value))} className="w-full accent-cyan" />
                <label htmlFor="vasps-range" className="text-xs">FIU-IND VASPs: {vasps}</label>
                <input id="vasps-range" type="range" min="1" max="30" value={vasps} onChange={e=>setVasps(Number(e.target.value))} className="w-full accent-cyan" />
                <div className="text-xs">ARR: ₹{arr.toLocaleString()}</div>
                <div className="text-xs">IO Time Saved: {timeSaved} hrs/month</div>
                <div className="text-xs">Funds Protected: ₹{fundsProtected.toLocaleString()}</div>
              </div>
            </div>
            <button onClick={() => setBriefOpen(false)} className="mt-4 px-3 py-2 bg-cyan text-black rounded font-semibold">Close</button>
          </div>
        </div>
      )}
    </div>
  )
}
