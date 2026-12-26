'use client'
import { useEffect, useState } from 'react'
import { api } from '../../../../lib/api'
import { sessionGet } from '../../../../lib/session'
import { toast } from 'sonner'
import Button from '../../../../components/ui/Button'
import Card from '../../../../components/ui/Card'
import Badge from '../../../../components/ui/Badge'
import Field from '../../../../components/ui/Field'
import EmptyState from '../../../../components/ui/EmptyState'
import Narrator from '../../../../components/Narrator'
import ErrorBanner from '../../../../components/ErrorBanner'

/**
 * @typedef {{ id: string, name: string, company: string }} ProviderMeta
 * @typedef {{ provider: string, configured: boolean, enabled?: boolean, source?: string, masked_hint?: string, created_by?: string, created_at?: string, updated_at?: string, key_fingerprint?: string }} ProviderRow
 * @typedef {{ providers?: ProviderRow[], llm_enabled?: boolean, active_provider?: string }} ProviderState
 * @typedef {{ provider: string, configured: boolean, source: string, masked_hint?: string, created_by?: string, updated_at?: string, key_fingerprint?: string }} ChainProviderRow
 */

const PROVIDERS = [
  { id: 'gemini', name: 'Google Gemini', company: 'Google LLC, United States' },
  { id: 'groq', name: 'Groq', company: 'Groq, Inc., United States' },
  { id: 'openai', name: 'OpenAI', company: 'OpenAI, L.L.C., United States' },
]

const CHAIN_PROVIDERS = [
  { id: 'etherscan', name: 'Etherscan', company: 'Etherscan, United States', covers: 'Ethereum address token transfers' },
  { id: 'tronscan', name: 'Tronscan', company: 'Tronscan, TRON network explorer', covers: 'TRON / TRC-20 address transfers' },
  { id: 'bitquery', name: 'Bitquery', company: 'Bitquery, United States', covers: 'Multi-chain transfer queries' },
]

const WARNING = 'This sends case data to a company outside India. It needs a lawful basis under the DPDP Act 2023, and it may breach the data-localisation expectations that apply to police data. Enable it only if your unit has cleared that use in writing.'

/**
 * Provider key page (BYOK). The key is typed once into a password field, sent
 * over the API, and cleared from the screen; only the server's mask comes back.
 */
export default function ProviderKeysPage() {
  const [state, setState] = useState(/** @type {ProviderState | null} */ (null))
  const [error, setError] = useState('')
  const [errorTitle, setErrorTitle] = useState('Provider settings could not be loaded')
  const [loading, setLoading] = useState(true)
  const [openProvider, setOpenProvider] = useState('')
  // 'save' opens the key form; 'enable' opens the same warning and ack, because
  // switching model calls on is the act that sends data out.
  const [intent, setIntent] = useState('save')
  const [keyValue, setKeyValue] = useState('')
  const [ack, setAck] = useState(false)
  const [busy, setBusy] = useState('')
  const [role, setRole] = useState(/** @type {string | null} */ (null))
  const [chainProviders, setChainProviders] = useState(/** @type {ChainProviderRow[]} */ ([]))
  const [openChain, setOpenChain] = useState('')
  const [chainKey, setChainKey] = useState('')
  const [chainAck, setChainAck] = useState(false)

  const canManage = role ? /lead investigator|admin|agency admin|senior/i.test(role) : false

  async function load() {
    setErrorTitle('Provider settings could not be loaded')
    setLoading(true)
    setError('')
    try {
      const [providerState, chainState] = await Promise.all([
        api('/api/v1/settings/providers'),
        api('/api/v1/settings/chain-keys'),
      ])
      setState(providerState)
      setChainProviders(chainState?.providers || [])
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    try { setRole(sessionGet('qnetra_role') || '') } catch {}
    load()
  }, [])

  /** @param {string} path @param {RequestInit & { timeoutMs?: number }} [options] */
  async function call(path, options) {
    setErrorTitle('The provider change could not be completed')
    setBusy(path)
    try {
      await api(path, options)
      setKeyValue('')
      setAck(false)
      setOpenProvider('')
      load()
      return true
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
      return false
    } finally {
      setBusy('')
    }
  }

  /** @param {string} provider */
  async function save(provider) {
    const ok = await call(`/api/v1/settings/providers/${provider}`, {
      method: 'PUT',
      body: JSON.stringify({ api_key: keyValue }),
    })
    if (ok) toast.success('Key saved. It is encrypted on the server and will not be shown again.')
  }

  /** @param {string} provider @param {boolean} enabled */
  async function toggle(provider, enabled) {
    const ok = await call(`/api/v1/settings/providers/${provider}/enabled`, {
      method: 'PUT',
      body: JSON.stringify({ enabled }),
    })
    if (ok) toast.success(enabled ? 'Provider enabled. Model calls still need LLM_ENABLED on the server.' : 'Provider disabled. The stored key is kept.')
  }

  /** @param {string} provider */
  async function remove(provider) {
    if (!window.confirm(`Remove the stored ${provider} key? This cannot be undone.`)) return
    const ok = await call(`/api/v1/settings/providers/${provider}`, { method: 'DELETE' })
    if (ok) toast.success('Stored key removed')
  }

  /** @param {string} id */
  async function saveChain(id) {
    setErrorTitle('The provider change could not be completed')
    setBusy(`chain-${id}`)
    setError('')
    try {
      await api(`/api/v1/settings/chain-keys/${id}`, { method: 'PUT', body: JSON.stringify({ api_key: chainKey }) })
      setChainKey('')
      setChainAck(false)
      setOpenChain('')
      await load()
      toast.success('Chain key saved. It is encrypted on the server and is never shown again.')
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setBusy('')
    }
  }

  /** @param {string} id */
  async function removeChain(id) {
    if (!window.confirm(`Remove the stored ${id} key? Address lookup for this provider turns off.`)) return
    setErrorTitle('The provider change could not be completed')
    setBusy(`chain-${id}`)
    setError('')
    try {
      await api(`/api/v1/settings/chain-keys/${id}`, { method: 'DELETE' })
      await load()
      toast.success('Chain key removed')
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setBusy('')
    }
  }

  const providers = state?.providers || []

  return (
    <div className="p-4 sm:p-6 space-y-4 min-w-0">
      <div>
        <h1 className="text-2xl font-bold text-cyan">Model provider keys</h1>
        <p className="text-sm text-slate-300 mt-1 max-w-2xl">
          Administrator settings for optional AI providers. Keys are encrypted on the server and cannot be read back; only the last four characters and a fingerprint are shown after saving.
        </p>
      </div>
      <Narrator screen="settings" />

      {role !== null && !canManage && (
        <div className="px-3 py-2 border border-amber-700 rounded text-amber-300 text-sm">
          Only an administrator or senior officer can read or change provider keys.
        </div>
      )}

      {state && <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-slate-400">Model calls:</span>
        {state.llm_enabled
          ? <Badge tone="warn">ON at the server</Badge>
          : <Badge tone="ok">OFF at the server</Badge>}
        {state.active_provider && <span className="text-slate-300">Enabled provider: <span className="font-mono">{state.active_provider}</span></span>}
        {!state.llm_enabled && <span className="text-xs text-slate-400">A saved or enabled key does not start model calls by itself.</span>}
      </div>}

      {error && (
        <ErrorBanner title={errorTitle} message={error} onRetry={canManage ? load : null} retrying={loading} retryLabel="Reload settings" />
      )}

      {loading && <div className="text-sm text-slate-400">Loading provider state…</div>}

      {!loading && !error && providers.length === 0 && (
        <EmptyState title="No provider state" message="The server returned no provider list." />
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
        {providers.map(provider => {
          const meta = PROVIDERS.find(p => p.id === provider.provider) || { name: provider.provider, company: 'the provider' }
          const open = openProvider === provider.provider
          return (
            <Card
              key={provider.provider}
              title={meta.name}
              actions={provider.configured
                ? <Badge tone={provider.enabled ? 'warn' : 'ok'}>{provider.enabled ? 'ENABLED' : 'DISABLED'}</Badge>
                : <Badge tone="neutral">NO KEY</Badge>}
            >
              <div className="space-y-3 text-xs">
                <div className="text-slate-400">{meta.company}</div>
                {provider.configured ? (
                  <div className="space-y-0.5">
                    <div className="font-mono text-slate-200">{provider.masked_hint}</div>
                    <div className="text-slate-400">Added by {provider.created_by} · changed {provider.updated_at || provider.created_at}</div>
                    <div className="font-mono text-slate-500 break-all">fingerprint {provider.key_fingerprint}</div>
                  </div>
                ) : (
                  <div className="text-slate-400">No key saved for this provider.</div>
                )}

                {open ? (
                  <div className="space-y-3 border border-edge rounded p-3">
                    <Field id={`provider-key-${provider.provider}`} label="Provider key" hint="Sent once. It cannot be read back.">
                      <input
                        id={`provider-key-${provider.provider}`}
                        type="password"
                        autoComplete="off"
                        spellCheck={false}
                        value={keyValue}
                        onChange={e => setKeyValue(e.target.value)}
                        className="w-full bg-obsidian border border-edge rounded px-3 py-2 font-mono"
                      />
                    </Field>
                    <div className="p-2 border border-amber-700 rounded bg-amber-950/40 text-amber-200">
                      {WARNING}
                    </div>
                    <label htmlFor={`ack-${provider.provider}`} className="flex items-start gap-2 text-amber-100">
                      <input
                        id={`ack-${provider.provider}`}
                        type="checkbox"
                        checked={ack}
                        onChange={e => setAck(e.target.checked)}
                        className="mt-0.5"
                      />
                      <span>I have a DPDP lawful basis for this transfer, and I accept the data-localisation risk.</span>
                    </label>
                    <div className="flex flex-wrap gap-2">
                      {intent === 'enable' ? (
                        <Button onClick={() => toggle(provider.provider, true)} disabled={!ack || busy !== ''}>
                          {busy ? 'Enabling…' : 'Enable provider'}
                        </Button>
                      ) : (
                        <Button onClick={() => save(provider.provider)} disabled={!ack || keyValue.trim().length < 8 || busy !== ''}>
                          {busy ? 'Saving…' : provider.configured ? 'Rotate key' : 'Save key'}
                        </Button>
                      )}
                      <Button variant="secondary" onClick={() => { setOpenProvider(''); setKeyValue(''); setAck(false) }}>Cancel</Button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    <Button variant="secondary" onClick={() => { setOpenProvider(provider.provider); setIntent('save'); setKeyValue(''); setAck(false) }} disabled={!canManage}>
                      {provider.configured ? 'Rotate key' : 'Add key'}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        if (provider.enabled) { toggle(provider.provider, false); return }
                        setIntent('enable')
                        setOpenProvider(provider.provider)
                        setKeyValue('')
                        setAck(false)
                      }}
                      disabled={!canManage || !provider.configured || busy !== ''}
                    >
                      {provider.enabled ? 'Disable' : 'Enable'}
                    </Button>
                    <Button variant="ghost" onClick={() => remove(provider.provider)} disabled={!canManage || !provider.configured || busy !== ''}>
                      Remove key
                    </Button>
                  </div>
                )}

                {!open && !provider.enabled && provider.configured && (
                  <div className="text-slate-400">Enabling needs the acknowledgement above. Disabling keeps the stored key.</div>
                )}
              </div>
            </Card>
          )
        })}
      </div>

      <div className="pt-2 space-y-3">
        <div>
          <h2 className="text-xl font-bold text-cyan">Blockchain data provider keys</h2>
          <p className="text-sm text-slate-300 mt-1 max-w-2xl">
            Optional address lookup services. Ethereum and TRON use a public source when no key is saved. A saved key overrides that source and is encrypted; only its mask, source and fingerprint are returned. Bitquery requires a key.
          </p>
        </div>
        {role !== null && !canManage && (
          <div className="px-3 py-2 border border-amber-700 rounded text-amber-300 text-sm">
            Only an administrator or senior officer can read or change chain provider keys.
          </div>
        )}
        {canManage && <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
          {CHAIN_PROVIDERS.map(meta => {
            const provider = chainProviders.find(p => p.provider === meta.id) || /** @type {ChainProviderRow} */ ({ provider: meta.id, configured: false, source: 'none' })
            const open = openChain === meta.id
            const busyKey = `chain-${meta.id}`
            return (
              <Card
                key={meta.id}
                title={meta.name}
                actions={provider.configured
                  ? <Badge tone={provider.source === 'env' ? 'info' : 'ok'}>{provider.source === 'env' ? 'ENV KEY' : 'KEY SAVED'}</Badge>
                  : <Badge tone="neutral">NO KEY</Badge>}
              >
                <div className="space-y-3 text-xs">
                  <div className="text-slate-400">{meta.company}</div>
                  <div className="text-slate-400">{meta.covers}</div>
                  {provider.configured ? (
                    <div className="space-y-0.5">
                      <div className="font-mono text-slate-200">{provider.masked_hint}</div>
                      <div className="text-slate-400">
                        Source: {provider.source}{provider.created_by ? ` · added by ${provider.created_by}` : ''}{provider.updated_at ? ` · changed ${provider.updated_at}` : ''}
                      </div>
                      {provider.key_fingerprint && <div className="font-mono text-slate-500 break-all">fingerprint {provider.key_fingerprint}</div>}
                    </div>
                  ) : (
                    <div className="text-slate-400">No key saved. Ethereum and TRON use the public source; Bitquery needs a key.</div>
                  )}

                  {open ? (
                    <div className="space-y-3 border border-edge rounded p-3">
                      <Field id={`chain-key-${meta.id}`} label={`${meta.name} API key`} hint="Sent once. It cannot be read back.">
                        <input
                          id={`chain-key-${meta.id}`}
                          type="password"
                          autoComplete="off"
                          spellCheck={false}
                          value={chainKey}
                          onChange={e => setChainKey(e.target.value)}
                          className="w-full bg-obsidian border border-edge rounded px-3 py-2 font-mono"
                        />
                      </Field>
                      <div className="p-2 border border-amber-700 rounded bg-amber-950/40 text-amber-200">
                        Saving this key lets staff address lookups send wallet addresses to {meta.name} outside India. Use it only with a lawful basis under the DPDP Act 2023. The key is never shown again.
                      </div>
                      <label htmlFor={`chain-ack-${meta.id}`} className="flex items-start gap-2 text-amber-100">
                        <input
                          id={`chain-ack-${meta.id}`}
                          type="checkbox"
                          checked={chainAck}
                          onChange={e => setChainAck(e.target.checked)}
                          className="mt-0.5"
                        />
                        <span>I have a lawful basis for this lookup, and I accept that the address leaves India.</span>
                      </label>
                      <div className="flex flex-wrap gap-2">
                        <Button onClick={() => saveChain(meta.id)} disabled={!chainAck || chainKey.trim().length < 8 || busy !== ''}>
                          {busy === busyKey ? 'Saving…' : provider.source === 'stored' ? 'Rotate key' : 'Save key'}
                        </Button>
                        <Button variant="secondary" onClick={() => { setOpenChain(''); setChainKey(''); setChainAck(false) }}>Cancel</Button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      <Button variant="secondary" onClick={() => { setOpenChain(meta.id); setChainKey(''); setChainAck(false) }} disabled={!canManage}>
                        {provider.source === 'stored' ? 'Rotate key' : 'Add key'}
                      </Button>
                      {provider.source === 'stored' && (
                        <Button variant="ghost" onClick={() => removeChain(meta.id)} disabled={!canManage || busy !== ''}>
                          Remove key
                        </Button>
                      )}
                    </div>
                  )}

                  {provider.source === 'env' && !open && (
                    <div className="text-slate-400">Set by the server environment. A key saved here overrides it for lookups.</div>
                  )}
                </div>
              </Card>
            )
          })}
        </div>}
      </div>

      <p className="text-sm text-slate-300 max-w-2xl">
        A stored key is encrypted on the server and read only for a model call or address lookup. Chain lookups send only the wallet address, never case notes.
      </p>
    </div>
  )
}
