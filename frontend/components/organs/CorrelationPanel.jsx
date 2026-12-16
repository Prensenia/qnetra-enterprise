'use client'
import { useState } from 'react'
import { correlateP2P } from '../../lib/api'
import Button from '../ui/Button'
import Badge from '../ui/Badge'
import Field from '../ui/Field'

const BANK_SAMPLE = '2026-09-08T10:31:04Z, 470000, 420192830192, WazirX'
const CHAIN_SAMPLE = '0xabc123, 2026-09-08T10:34:23Z, 0xhotwallet, 0xdeposit, 5200, USDT, ethereum, WazirX'

/** @param {string} value */
function toAmount(value) {
  return Number(String(value || '').replace(/[₹,\s"']/g, ''))
}

/** @param {string} text */
function parseBankRows(text) {
  const rows = []
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.trim()
    if (!line) continue
    const cols = line.split(',').map(c => c.trim().replace(/^"|"$/g, ''))
    if (/^(timestamp|date)$/i.test(cols[0])) continue
    const amount = toAmount(cols[1])
    if (!cols[0] || !Number.isFinite(amount) || amount <= 0) continue
    rows.push({
      timestamp: cols[0],
      amount,
      utr: cols[2] || '',
      counterparty: cols[3] || '',
      direction: cols[4] || 'debit',
    })
  }
  return rows
}

/** @param {string} text */
function parseChainTransfers(text) {
  const rows = []
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.trim()
    if (!line) continue
    const cols = line.split(',').map(c => c.trim().replace(/^"|"$/g, ''))
    if (/^(tx_?hash|hash)$/i.test(cols[0])) continue
    const amount = toAmount(cols[4])
    if (!cols[0] || !cols[2] || !cols[3] || !Number.isFinite(amount) || amount <= 0) continue
    rows.push({
      tx_hash: cols[0],
      timestamp: cols[1] || '',
      from: cols[2],
      to: cols[3],
      amount,
      token: cols[5] || 'USDT',
      chain: cols[6] || 'unknown',
      exchange: cols[7] || '',
    })
  }
  return rows
}

/** @type {Record<string, 'warn' | 'info' | 'neutral'>} */
const CONFIDENCE_TONE = { high: 'warn', medium: 'info', low: 'neutral' }

/** @param {unknown} value @returns {string} */
function inr(value) {
  const n = Number(value)
  return Number.isFinite(n) ? `₹${n.toLocaleString('en-IN')}` : '—'
}

/**
 * Deterministic P2P / fiat-to-crypto correlation panel. The server does all
 * scoring; the screen sends rows the officer pasted or typed and renders the
 * hypothesis with its reasons and its limits. It never labels a match as proof.
 */
/**
 * @typedef {{ amount?: number | string, timestamp?: string, utr?: string, counterparty?: string }} BankRow
 * @typedef {{ amount?: number | string, token?: string, tx_hash?: string, from?: string, to?: string, timestamp?: string }} ChainTransfer
 * @typedef {{ points?: number, detail?: string }} Reason
 * @typedef {{ confidence?: string, score?: number, time_gap_seconds?: number, amount_difference_pct?: number, bank_row?: BankRow, chain_transfer?: ChainTransfer, reasons?: Reason[], does_not_prove?: string[] }} Candidate
 * @typedef {{ value?: number, source?: string, date?: string, reason?: string }} RateInfo
 * @typedef {{ candidate_count?: number, inputs?: { bank_rows?: number, chain_transfers?: number }, ai_used?: boolean, engine_version?: string, skipped?: { bank_rows?: number, chain_transfers?: number }, does_not_prove?: string[], legal_disclaimer?: string, rate?: RateInfo, candidates?: Candidate[] }} CorrelationResult
 */

/** @param {{ caseId?: string }} props */
export default function CorrelationPanel({ caseId = '' }) {
  const [bankText, setBankText] = useState('')
  const [chainText, setChainText] = useState('')
  const [rate, setRate] = useState('')
  const [rateSource, setRateSource] = useState('')
  const [rateDate, setRateDate] = useState('')
  const [result, setResult] = useState(/** @type {CorrelationResult | null} */ (null))
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  function loadSample() {
    setBankText(BANK_SAMPLE)
    setChainText(CHAIN_SAMPLE)
    setRate('90.3846')
    setRateSource('exchange daily average')
    setRateDate('2026-09-08')
    setError('')
  }

  async function run() {
    if (pending) return
    setError('')
    const bankRows = parseBankRows(bankText)
    const chainTransfers = parseChainTransfers(chainText)
    if (!bankRows.length) {
      setResult(null)
      setError('Add at least one bank row: timestamp, amount, UTR, counterparty (one per line).')
      return
    }
    if (!chainTransfers.length) {
      setResult(null)
      setError('Add at least one chain transfer: tx_hash, timestamp, from, to, amount, token, chain, exchange.')
      return
    }
    /** @type {Record<string, unknown>} */
    const payload = {
      case_id: caseId || null,
      bank_rows: bankRows,
      chain_transfers: chainTransfers,
    }
    const rateNumber = toAmount(rate)
    if (String(rate).trim() !== '' && Number.isFinite(rateNumber) && rateNumber > 0) {
      payload.usdt_inr_rate = rateNumber
      payload.rate_source = rateSource.trim()
      payload.rate_date = rateDate.trim()
    }
    setPending(true)
    try {
      setResult(await correlateP2P(payload))
    } catch (err) {
      setResult(null)
      setError(String(err instanceof Error ? err.message : err).slice(0, 200))
    } finally {
      setPending(false)
    }
  }

  const rateInfo = result?.rate || null
  const candidates = result?.candidates || []

  return (
    <div className="space-y-3 text-xs min-w-0">
      <p className="text-slate-400 leading-snug">
        Deterministic rules — no AI. The engine compares bank debits with chain transfers and returns leads to check, not proof.
      </p>

      <Field
        id="corr-bank-rows"
        label="Bank debits (CSV: timestamp, amount, UTR, counterparty)"
        hint="One row per line. Copy the time as it appears in the statement and state the timezone if it is not UTC."
      >
        <textarea
          id="corr-bank-rows"
          value={bankText}
          onChange={e => setBankText(e.target.value)}
          rows={3}
          spellCheck={false}
          placeholder="2026-09-08T10:31:04Z, 470000, 420192830192, WazirX"
          className="w-full min-w-0 bg-obsidian border border-edge rounded px-2 py-1.5 font-mono text-xs"
        />
      </Field>

      <Field
        id="corr-chain-transfers"
        label="Chain transfers (CSV: tx_hash, timestamp, from, to, amount, token, chain, exchange)"
        hint="Use USDT or another stablecoin value the server can convert with a dated, sourced rate."
      >
        <textarea
          id="corr-chain-transfers"
          value={chainText}
          onChange={e => setChainText(e.target.value)}
          rows={3}
          spellCheck={false}
          placeholder="0xabc123, 2026-09-08T10:34:23Z, 0xhotwallet, 0xdeposit, 5200, USDT, ethereum, WazirX"
          className="w-full min-w-0 bg-obsidian border border-edge rounded px-2 py-1.5 font-mono text-xs"
        />
      </Field>

      <details className="border border-edge rounded p-2">
        <summary className="cursor-pointer text-slate-300">Conversion rate (optional, needs source and date)</summary>
        <div className="mt-2 space-y-2">
          <Field id="corr-rate" label="USDT to INR rate">
            <input id="corr-rate"
              type="number"
              min="0"
              step="0.0001"
              value={rate}
              onChange={e => setRate(e.target.value)}
              placeholder="e.g. 90.3846"
              className="w-full bg-obsidian border border-edge rounded px-2 py-1"
            />
          </Field>
          <Field id="corr-rate-source" label="Rate source">
            <input id="corr-rate-source"
              value={rateSource}
              onChange={e => setRateSource(e.target.value)}
              placeholder="e.g. exchange daily average"
              className="w-full bg-obsidian border border-edge rounded px-2 py-1"
            />
          </Field>
          <Field id="corr-rate-date" label="Rate date">
            <input id="corr-rate-date"
              type="date"
              value={rateDate}
              onChange={e => setRateDate(e.target.value)}
              className="w-full bg-obsidian border border-edge rounded px-2 py-1"
            />
          </Field>
          <p className="text-[11px] text-slate-400">
            Without a rate, a source and a date, the amount match is not scored and the reason is shown on the result.
          </p>
        </div>
      </details>

      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={run} disabled={pending}>{pending ? 'Correlating…' : 'Correlate'}</Button>
        <Button variant="secondary" onClick={loadSample} disabled={pending}>Load sample</Button>
      </div>

      {error && (
        <div role="alert" className="p-2 border border-red-700 rounded text-red-300 break-words">
          {error}
          <button type="button" onClick={run} disabled={pending} className="ml-2 underline text-red-200">Try again</button>
        </div>
      )}

      <div aria-live="polite" className="space-y-2">
        {result && (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="warn">HYPOTHESIS — NOT PROOF</Badge>
              <span className="text-slate-300">
                {result.candidate_count || 0} candidate pair{(result.candidate_count || 0) === 1 ? '' : 's'} from{' '}
                {result.inputs?.bank_rows ?? 0} bank rows and {result.inputs?.chain_transfers ?? 0} chain transfers.
              </span>
            </div>
            {result.ai_used === false && (
              <div className="text-[11px] text-slate-400">Engine {result.engine_version} · deterministic · no model call</div>
            )}
            {rateInfo && (
              <div className="text-[11px] text-slate-400">
                {rateInfo.value
                  ? `Rate used: 1 USDT = ₹${rateInfo.value} (${rateInfo.source || 'no source'}, ${rateInfo.date || 'no date'})`
                  : `Rate not used: ${rateInfo.reason || 'no rate supplied'}. Amount match was not scored.`}
              </div>
            )}
            {(result.skipped?.bank_rows || result.skipped?.chain_transfers) ? (
              <div className="text-[11px] text-slate-400">
                Skipped: {result.skipped?.bank_rows || 0} bank rows, {result.skipped?.chain_transfers || 0} chain transfers (incomplete or unreadable).
              </div>
            ) : null}

            {candidates.length === 0 && (
              <div className="p-2 border border-edge rounded text-slate-300">
                No candidate pair fell inside the time window and amount tolerance. That does not mean there is no link; check the timezone, the rate and whether the exchange records are complete.
              </div>
            )}

            {candidates.map((c, i) => (
              <div key={`${c.chain_transfer?.tx_hash || i}-${i}`} className="border border-edge rounded p-2 space-y-2 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-slate-200">#{i + 1}</span>
                  <Badge tone={CONFIDENCE_TONE[c.confidence || ''] || 'neutral'}>
                    {String(c.confidence || 'unscored').toUpperCase()} confidence
                  </Badge>
                  <span className="text-slate-300">Score {c.score}/100</span>
                </div>

                <div className="grid grid-cols-1 gap-1">
                  <div className="text-slate-400">Bank debit</div>
                  <div className="font-mono break-all text-slate-200">
                    {inr(c.bank_row?.amount)} · {c.bank_row?.timestamp || '—'}
                  </div>
                  <div className="text-slate-400 break-words">
                    UTR {c.bank_row?.utr || '—'} · {c.bank_row?.counterparty || 'counterparty not given'}
                  </div>
                  <div className="text-slate-400">Chain transfer</div>
                  <div className="font-mono break-all text-slate-200">
                    {c.chain_transfer?.amount} {c.chain_transfer?.token || ''}
                    {rateInfo?.value ? ` · ${inr(Number(c.chain_transfer?.amount || 0) * rateInfo.value)} at rate` : ''}
                  </div>
                  <div className="font-mono break-all text-slate-300">
                    {c.chain_transfer?.tx_hash}
                  </div>
                  <div className="break-all text-slate-300">
                    {c.chain_transfer?.from} → {c.chain_transfer?.to} · {c.chain_transfer?.timestamp || '—'}
                  </div>
                </div>

                <div className="text-slate-300">
                  Time gap: {c.time_gap_seconds}s
                  {typeof c.amount_difference_pct === 'number' ? ` · Amount difference: ${c.amount_difference_pct}%` : ' · Amount difference not computed'}
                </div>

                <div>
                  <div className="text-slate-400 mb-0.5">Why the engine scored it</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                    {(c.reasons || []).map((r, j) => (
                      <li key={j} className="break-words">
                        <span className="font-mono text-cyan">+{r.points}</span> {r.detail}
                      </li>
                    ))}
                  </ul>
                </div>

                <details>
                  <summary className="cursor-pointer text-amber-300">What this does not prove</summary>
                  <ul className="list-disc pl-4 mt-1 space-y-0.5 text-slate-300">
                    {(c.does_not_prove || result.does_not_prove || []).map((d, j) => (
                      <li key={j} className="break-words">{d}</li>
                    ))}
                  </ul>
                </details>
              </div>
            ))}

            {result.legal_disclaimer && (
              <p className="text-[11px] text-slate-400 leading-snug">{result.legal_disclaimer}</p>
            )}
          </>
        )}
      </div>
    </div>
  )
}
