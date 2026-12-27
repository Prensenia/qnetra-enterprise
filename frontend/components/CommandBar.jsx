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
  const text = 'text-slate-300'
  return (
    <div className="flex items-center gap-1.5" title={title}>
      <span className={`w-2 h-2 rounded-full ${tone}`} />
      <span className={`text-xs ${text}`}>{label}</span>
    </div>
  )
}

/**
 * @typedef {{ status?: string, database_connected?: boolean, database?: { connected?: boolean }, graph?: { enabled?: boolean, status?: string }, rpc_adapter?: string }} HealthStatus
 * @typedef {{ id: string, risk: number | string, type: string, status: string }} LookupResult
 */

export default function CommandBar() {
  const router = useRouter()
  const [health, setHealth] = useState(/** @type {HealthStatus | null} */ (null))
  const [engine, setEngine] = useState('Checking...')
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
    // Case ids include the seeded CP-CYBER-... jury case as well as CYB-...;
    // both must open the case, not run a wallet lookup.
    if (/^(CYB|CP-CYBER)-/i.test(q)) return router.push(`/officer/investigate/${q.toUpperCase()}`)
    // Same scorer the workspace uses, so a repeat lookup of one identifier gets
    // the same answer. On a scorer failure the panel says so and shows no score.
    const looksLikeWallet = q.startsWith('0x') || q.startsWith('T')
    setLookup({ id: q, risk: '…', type: looksLikeWallet ? 'CryptoWallet' : 'UPI', status: 'Scoring' })
    try {
      const res = await fetchWalletRisk(q)
      setLookup({ id: q, risk: res.score, type: looksLikeWallet ? 'CryptoWallet' : 'UPI', status: res.risk_level })
    } catch {
      setLookup({ id: q, risk: '—', type: looksLikeWallet ? 'CryptoWallet' : 'UPI', status: 'Scorer unavailable' })
    }
  }

  // Each dot is driven by its own field. /health reports the real state per
  // dependency; no pill is green from a single ok boolean.
  const dbConnected = health?.database_connected === true || health?.database?.connected === true
  const dbState = dbConnected ? 'up' : health ? 'down' : 'off'
  // Neo4j is optional: enabled but unreachable is a warning state, not off and
  // not green, because graph reads then fall back to the stored case data.
  const graphOn = health?.graph?.enabled === true
  const graphReachable = health?.graph?.status !== 'unreachable'
  const graphState = graphOn ? (graphReachable ? 'up' : 'down') : 'off'
  // The RPC answer names the adapters the API would really call. Anything but
  // a real source list (or 'none') keeps the pill off.
  const rpcAdapter = typeof health?.rpc_adapter === 'string' ? health.rpc_adapter : ''
  const rpcState = rpcAdapter && rpcAdapter !== 'none' ? 'up' : 'off'

  return (
    <div className="min-h-14 bg-panel/80 backdrop-blur border-b border-edge flex flex-wrap items-center px-4 py-1.5 gap-x-4 gap-y-1 relative">
      <div className="flex shrink-0 items-center gap-2">
        <Activity className="text-cyan" size={20} />
        <span className="font-bold text-cyan tracking-wider">Q-NETRA</span>
        <span className="text-xs text-slate-400">Cybernautics</span>
      </div>

      {/* Below 640 px the search field takes its own full-width row last, so
          the placeholder and typed case id are not clipped by the status pills. */}
      <form onSubmit={search} className="order-last w-full sm:order-none sm:w-auto sm:flex-1 sm:max-w-md">
        <div className="relative">
          <Search className="absolute left-2 top-1/2 -translate-y-1/2 text-slate-500" size={14} />
          <input value={query} onChange={e=>setQuery(e.target.value)} aria-label="Search FIR ID, wallet or UPI" placeholder="Search FIR ID, wallet, UPI..." className="w-full bg-obsidian border border-edge rounded pl-8 pr-3 py-1.5 text-xs" />
        </div>
      </form>

      <div className="flex shrink-0 items-center gap-2">
        <Pill label="PostgreSQL" state={dbState} title={dbConnected ? 'Database connected' : 'Database not reachable'} />
        <Pill label="Neo4j" state={graphState} title={graphOn ? (graphReachable ? 'Graph queries enabled' : 'Neo4j enabled but unreachable — reads fall back to the stored case data') : 'Optional — graph reads fall back to the case data'} />
        <Pill label="RPC" state={rpcState} title={rpcState === 'up' ? `On-chain sources: ${rpcAdapter}` : 'No on-chain data source configured'} />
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
