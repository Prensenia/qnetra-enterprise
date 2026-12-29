'use client'
import { useState } from 'react'
import { calculateDilution } from '../../lib/api'
import Button from '../ui/Button'
import Field from '../ui/Field'

/**
 * Proportional dilution calculator. Every ratio comes from the server; this
 * screen only sends the hops the officer typed. A case id stores the result
 * on that case so the dossier prints the same numbers.
 */
/**
 * @typedef {{ wallet_address: string, pre_balance: number, received_amount: number }} DilutionHop
 * @typedef {{ steps?: Array<DilutionHop & { new_ratio: number }>, method?: string, method_reason?: string, legal_disclaimer?: string }} DilutionResult
 */

/** @param {{ caseId?: string | null }} props */
export default function DilutionCalculator({ caseId = null }) {
  const [initial, setInitial] = useState(0.5)
  const [hops, setHops] = useState(/** @type {DilutionHop[]} */ ([{ wallet_address: 'W1', pre_balance: 1000, received_amount: 500 }]))
  const [show, setShow] = useState(false)
  const [result, setResult] = useState(/** @type {DilutionResult | null} */ (null))
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  function addHop() {
    setHops([...hops, { wallet_address: `W${hops.length + 1}`, pre_balance: 1000, received_amount: 500 }])
  }

  async function calc() {
    // The button used to fire and forget: a rejected request left the last
    // result on screen as if it were current.
    if (!Number.isFinite(initial) || initial < 0 || initial > 1) {
      setError('Initial ratio must be a number between 0 and 1.')
      return
    }
    if (hops.some(h => !Number.isFinite(h.pre_balance) || !Number.isFinite(h.received_amount) || h.pre_balance < 0 || h.received_amount < 0)) {
      setError('Every hop needs a pre-balance and a received amount of 0 or more.')
      return
    }
    setPending(true)
    setError('')
    try {
      setResult(await calculateDilution({ initial_taint_ratio: initial, hops, ...(caseId ? { case_id: caseId } : {}) }))
    } catch (err) {
      setResult(null)
      setError(String(err instanceof Error ? err.message : err).slice(0, 160))
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-end gap-2">
        <Field id="dilution-initial-ratio" label="Initial Ratio" className="w-28">
          <input
            id="dilution-initial-ratio"
            type="number"
            step="0.01"
            min="0"
            max="1"
            value={initial}
            onChange={e => setInitial(parseFloat(e.target.value))}
            className="bg-obsidian border border-edge rounded px-2 py-1 w-full"
          />
        </Field>
      </div>
      <div className="flex gap-2 text-xs text-slate-400">
        <div className="w-24">Wallet</div>
        <div className="w-20">Pre-balance</div>
        <div className="w-20">Received</div>
      </div>
      {hops.map((h, i) => (
        <div key={i} className="flex gap-2">
          <input aria-label={`Wallet for hop ${i + 1}`} value={h.wallet_address} onChange={e => { const nh = [...hops]; nh[i].wallet_address = e.target.value; setHops(nh) }} className="bg-obsidian border border-edge rounded px-2 py-1 w-24 min-w-0" />
          <input aria-label={`Pre-balance for hop ${i + 1}`} type="number" value={h.pre_balance} onChange={e => { const nh = [...hops]; nh[i].pre_balance = parseFloat(e.target.value); setHops(nh) }} className="bg-obsidian border border-edge rounded px-2 py-1 w-20 min-w-0" />
          <input aria-label={`Received amount for hop ${i + 1}`} type="number" value={h.received_amount} onChange={e => { const nh = [...hops]; nh[i].received_amount = parseFloat(e.target.value); setHops(nh) }} className="bg-obsidian border border-edge rounded px-2 py-1 w-20 min-w-0" />
        </div>
      ))}
      <div className="flex items-center gap-2">
        <Button variant="secondary" onClick={addHop}>Add Hop</Button>
        <Button onClick={calc} disabled={pending}>{pending ? 'Calculating…' : 'Calculate'}</Button>
      </div>
      <div className="text-xs text-slate-400">New Ratio = Dirty Received ÷ Total Balance Post-Receipt</div>
      <div className="text-xs text-slate-400">Method: proportional dilution (proportional_dilution_v1). Pre-balance is treated as clean, so each receipt splits the tainted amount by the balance it joins.</div>
      <label htmlFor="dilution-show-steps" className="flex items-center gap-1">
        <input id="dilution-show-steps" type="checkbox" checked={show} onChange={e => setShow(e.target.checked)} />
        Show Step-by-Step Calculation
      </label>
      {error && <div role="alert" className="text-xs text-red-400">{error}</div>}
      {result && (
        <div className="text-xs text-slate-300">
          Method: {result.method || 'proportional_dilution_v1'}{result.method_reason ? ` — ${result.method_reason}` : ''}
        </div>
      )}
      {result && show && (
        <div className="space-y-1">
          {(result.steps || []).map((s, i) => <div key={i} className="break-words font-mono text-xs">{s.wallet_address}: New Ratio = ({s.received_amount} * ratio) / ({s.pre_balance} + {s.received_amount}) = {Number(s.new_ratio).toFixed(4)}</div>)}
          <div className="text-xs text-slate-400">{result.legal_disclaimer}</div>
        </div>
      )}
    </div>
  )
}
