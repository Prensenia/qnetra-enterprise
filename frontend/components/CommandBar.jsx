'use client'
import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { Activity, Search, LogOut } from 'lucide-react'
import { api, fetchWalletRisk } from '../lib/api'
import { sessionGet, clearSession } from '../lib/session'

/** @param {{ label: string, state: string, title: string }} props */
function Pill({ label, state, title }) {
  const tone = state === 'up'
    ? 'bg-healthy'
    : state === 'off'
      ? 'bg-slate-500'
      : 'bg-critical'
  const text = state === 'up' ? 'text-slate-400' : 'text-slate-500'
  return (
    <div className="flex items-center gap-1.5" title={title}>
      <span className={`w-2 h-2 rounded-full ${tone}`} />
      <span className={`text-xs ${text}`}>{label}</span>
    </div>
  )
}

/**
 * @typedef {{ status?: string, database?: { connected?: boolean }, graph?: { enabled?: boolean }, rpc_adapter?: string }} HealthStatus
 * @typedef {{ id: string, risk: number | string, type: string, status: string }} LookupResult
 */

export default function CommandBar() {
  const router = useRouter()
  const [health, setHealth] = useState(/** @type {HealthStatus | null} */ (null))
  const [engine, setEngine] = useState('Checking...')
  const [agency, setAgency] = useState('Cyber Cell Unit - Chandigarh')
  const [query, setQuery] = useState('')
  const [lookup, setLookup] = useState(/** @type {LookupResult | null} */ (null))
  const [role, setRole] = useState('Lead Investigator')

  // localStorage is not available during SSR; read it after mount so the
  // rendered role never mismatches the server HTML.
  useEffect(() => {
    try {
      const stored = sessionGet('qnetra_role')
      if (stored) setRole(stored)
    } catch {}
  }, [])

  useEffect(() => {
    const poll = () => {
      api('/health')
        .then(h => { setHealth(h); setEngine('Connected FastAPI') })
        .catch(() => { setHealth({ status: 'offline' }); setEngine('API unreachable') })
    }
    poll()
    const id = setInterval(poll, 10000)
    return () => clearInterval(id)
  }, [])

  function logout() {
    clearSession()
    router.push('/login')
  }

  /** @param {import('react').FormEvent} e */
  async function search(e) {
    e.preventDefault()
    const q = query.trim()
    if (!q) return
    if (q.toUpperCase().startsWith('CYB-')) return router.push(`/officer/investigate/${q.toUpperCase()}`)
    // Same scorer the workspace uses, so a repeat lookup of one identifier cannot
    // return a different number on stage. Offline it resolves to the seeded score.
    const looksLikeWallet = q.startsWith('0x') || q.startsWith('T')
    setLookup({ id: q, risk: '…', type: looksLikeWallet ? 'CryptoWallet' : 'UPI', status: 'Scoring' })
    try {
      const res = await fetchWalletRisk(q)
      setLookup({ id: q, risk: res.score, type: looksLikeWallet ? 'CryptoWallet' : 'UPI', status: res.risk_level })
    } catch {
      setLookup({ id: q, risk: '—', type: looksLikeWallet ? 'CryptoWallet' : 'UPI', status: 'Scorer unavailable' })
    }
  }

  // Each dot is driven by its own field. /health reports the graph as disabled
  // and the RPC adapter as a fallback, and both were shown green from one boolean.
  const dbState = health?.database?.connected === true ? 'up' : health ? 'down' : 'off'
  const graphState = health?.graph?.enabled === true ? 'up' : 'off'
  const rpcState = health?.rpc_adapter === 'live' ? 'up' : 'off'

  return (
    <div className="min-h-14 bg-panel/80 backdrop-blur border-b border-edge flex flex-wrap items-center px-4 py-1.5 gap-x-4 gap-y-1 relative">
      <div className="flex items-center gap-2">
        <Activity className="text-cyan" size={20} />
        <span className="font-bold text-cyan tracking-wider">Q-NETRA</span>
        <span className="text-xs text-slate-400">Cybernautics</span>
      </div>

      <select value={agency} onChange={e=>setAgency(e.target.value)} className="bg-obsidian border border-edge rounded px-2 py-1 text-xs">
        <option>Cyber Cell Unit - Chandigarh</option>
        <option>HDFC-ICICI AML Desk</option>
        <option>FIU-IND Sandbox</option>
      </select>

      <form onSubmit={search} className="flex-1 max-w-md">
        <div className="relative">
          <Search className="absolute left-2 top-1/2 -translate-y-1/2 text-slate-500" size={14} />
          <input value={query} onChange={e=>setQuery(e.target.value)} aria-label="Search FIR ID, wallet or UPI" placeholder="Search FIR ID, wallet, UPI..." className="w-full bg-obsidian border border-edge rounded pl-8 pr-3 py-1.5 text-xs" />
        </div>
      </form>

      <div className="flex items-center gap-2">
        <Pill label="PostgreSQL" state={dbState} title={health?.database?.connected ? 'Database connected' : 'Database not reachable'} />
        <Pill label="Neo4j" state={graphState} title={health?.graph?.enabled ? 'Graph queries enabled' : 'Optional — graph reads fall back to the case data'} />
        <Pill label="RPC" state={rpcState} title={health?.rpc_adapter === 'live' ? 'On-chain RPC configured' : 'Fallback simulator — no on-chain RPC configured'} />
      </div>

      <span className="text-xs px-2 py-1 border border-edge rounded text-slate-400">{engine}</span>
      {lookup && (
        <div className="absolute top-full mt-1 left-1/2 -translate-x-1/2 bg-panel border border-edge rounded p-3 z-50 w-80 max-w-[calc(100vw-2rem)]">
          <div className="text-xs font-bold text-cyan mb-1">Quick Lookup</div>
          <div className="text-xs text-slate-300">Identifier: {lookup.id}</div>
          <div className="text-xs text-slate-300">Type: {lookup.type}</div>
          <div className="text-xs text-critical">Risk: {typeof lookup.risk === 'number' ? `${lookup.risk}/100` : lookup.risk}{lookup.status ? ` (${lookup.status})` : ''}</div>
          <button onClick={() => setLookup(null)} className="mt-2 text-xs text-slate-400 underline">Close</button>
        </div>
      )}
      <div className="flex items-center gap-2 ml-2">
        <span className="px-2 py-1 text-xs border border-cyan/40 rounded text-cyan">{role}</span>
        <button onClick={logout} className="p-1.5 border border-edge rounded hover:border-critical" aria-label="Sign out"><LogOut size={14} /></button>
      </div>
    </div>
  )
}
