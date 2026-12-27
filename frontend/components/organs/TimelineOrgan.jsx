'use client'
import { useState } from 'react'
import Badge from '../ui/Badge'

/**
 * @typedef {{ id?: string, timestamp?: string, source?: string, target?: string, amount?: number | string | null, asset?: string | null, decimals?: number | null, status?: string | null, token?: string, direction?: string, evidence_id?: string, source_locator?: string, verification_status?: string, evidence_type?: string, confidence?: number, label?: string, type?: string }} GraphItem
 * @typedef {{ evidenceId: string, sourceLocator: string, status: string, confidence?: number }} Provenance
 * @typedef {{ id: string, kind: string, timestamp: string, source?: string, target?: string, amount?: number | string, asset: string, status?: string, direction?: string, nodeType?: string, provenance: Provenance, selectId?: string }} TimelineEvent
 */

/** @type {Record<string, 'ok' | 'danger' | 'warn'>} */
const STATUS_TONES = { success: 'ok', failed: 'danger', pending: 'warn' }

// Show only the three known transfer status words; anything else stays blank.
/** @param {unknown} value @returns {string} */
function edgeStatus(value) {
  const text = String(value || '').trim().toLowerCase()
  return Object.prototype.hasOwnProperty.call(STATUS_TONES, text) ? text : ''
}

// Why: a hop list is not a timeline. This merges every dated graph artefact
// (hops and entities) and keeps the exhibit provenance on each row.
/** @param {{ timestamp?: string } | null | undefined} event @returns {number | null} */
function eventTime(event) {
  const parsed = Date.parse(event?.timestamp || '')
  return Number.isFinite(parsed) ? parsed : null
}

// Why: every row needs an explicit provenance block, and a missing status is
// alleged, never "confirmed".
/** @param {GraphItem} [item] @returns {Provenance} */
function provenanceOf(item) {
  return {
    evidenceId: item?.evidence_id || '',
    sourceLocator: item?.source_locator || '',
    status: item?.verification_status || item?.evidence_type || 'alleged',
    confidence: item?.confidence,
  }
}

// Why: edges and nodes become one event shape so one sort and one filter
// decide the order an examiner reads.
/** @param {GraphItem[]} edges @param {GraphItem[]} nodes @returns {TimelineEvent[]} */
function buildEvents(edges, nodes) {
  const hopEvents = edges.map((edge, index) => ({
    id: `hop-${edge.id || index}`,
    kind: 'hop',
    timestamp: edge.timestamp || '',
    source: edge.source,
    target: edge.target,
    amount: edge.amount,
    asset: edge.asset || edge.token || '',
    status: edgeStatus(edge.status),
    direction: edge.direction || 'outbound',
    provenance: provenanceOf(edge),
    selectId: edge.source,
  }))
  const entityEvents = nodes
    .filter(node => node && node.timestamp)
    .map((node, index) => ({
      id: `entity-${node.id || index}`,
      kind: 'entity',
      timestamp: node.timestamp || '',
      source: node.id,
      target: node.label || node.id,
      amount: node.amount ?? undefined,
      asset: node.asset || '',
      nodeType: node.type || 'NODE',
      provenance: provenanceOf(node),
      selectId: node.id,
    }))
  return /** @type {TimelineEvent[]} */ ([...hopEvents, ...entityEvents]).slice().sort((a, b) => {
    const ta = eventTime(a)
    const tb = eventTime(b)
    if (ta === null && tb === null) return 0
    if (ta === null) return 1
    if (tb === null) return -1
    return ta - tb
  })
}

// Why: keeps the screen readable when a case has many artefact rows.
/** @param {TimelineEvent} event @param {string} filter @returns {boolean} */
function matchesFilter(event, filter) {
  if (filter === 'ALL') return true
  if (filter === 'ENTITY') return event.kind === 'entity'
  const isCrypto = String(event.asset || '').toUpperCase() !== 'INR'
  if (filter === 'BANK') return event.kind === 'hop' && !isCrypto
  if (filter === 'CRYPTO') return event.kind === 'hop' && isCrypto
  return true
}

// Why: elapsed time is only meaningful when both rows carry a readable time.
/** @param {TimelineEvent} a @param {TimelineEvent} b @returns {number | null} */
function secondsBetween(a, b) {
  const t1 = eventTime(a)
  const t2 = eventTime(b)
  if (t1 === null || t2 === null) return null
  return Math.max(0, Math.round((t2 - t1) / 1000))
}

// Why: one UTC label per row makes the displayed order checkable, while the
// stored timestamp stays visible as the original exhibit value.
/** @param {TimelineEvent} event @returns {string} */
function utcLabel(event) {
  const time = eventTime(event)
  return time === null ? 'time not parseable' : new Date(time).toISOString()
}

/** @param {{ edges?: GraphItem[], nodes?: GraphItem[], onNodeSelect?: (id: string) => void }} props */
export default function TimelineOrgan({ edges = [], nodes = [], onNodeSelect }) {
  const [selected, setSelected] = useState(/** @type {string | null} */ (null))
  const [filter, setFilter] = useState('ALL')
  const events = buildEvents(edges, nodes)
  const filtered = events.filter(event => matchesFilter(event, filter))

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-center justify-between mb-2">
        <div className="text-sm font-bold text-cyan">Merged Artefact Timeline</div>
        <select value={filter} onChange={e => setFilter(e.target.value)} className="bg-obsidian border border-edge rounded text-xs px-1">
          <option value="ALL">All Events</option>
          <option value="BANK">Bank Edges</option>
          <option value="CRYPTO">Crypto Edges</option>
          <option value="ENTITY">Entity Records</option>
        </select>
      </div>
      {filtered.map((event, i) => (
        <div key={event.id} className={`border-l-2 pl-3 pb-3 cursor-pointer transition-colors ${selected === event.id ? 'border-cyan bg-cyan/5' : 'border-slate-600 hover:border-slate-400'}`} onClick={() => { setSelected(event.id); if (onNodeSelect && event.selectId) onNodeSelect(event.selectId) }}>
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`px-2 py-0.5 rounded text-xs font-bold ${event.kind === 'entity' ? 'bg-slate-700 text-slate-200' : String(event.asset || '').toUpperCase() === 'INR' ? 'bg-blue-900 text-blue-300' : 'bg-red-900 text-red-300'}`}>
              {event.kind === 'entity' ? 'ENTITY' : String(event.asset || '').toUpperCase() === 'INR' ? 'BANK' : 'CRYPTO'}
            </span>
            {event.kind === 'hop' && event.direction === 'inbound' && <span className="text-slate-400">inbound</span>}
            {event.kind === 'hop' && event.status && <Badge tone={STATUS_TONES[event.status] || 'neutral'}>{event.status}</Badge>}
            <span className="text-slate-300 font-medium">{event.source} → {event.target}</span>
            {i > 0 && secondsBetween(filtered[i - 1], event) !== null && <span className="text-amber-400 text-xs">[+{secondsBetween(filtered[i - 1], event)} sec]</span>}
          </div>
          <div className="text-slate-400 mt-1">
            {event.kind === 'entity' ? `${event.nodeType} • ${event.amount ?? 'amount not recorded'} ${event.asset}` : `${event.amount} ${event.asset}`} • {event.timestamp || 'timestamp not recorded'} • UTC {utcLabel(event)}
          </div>
          <div className="text-xs text-slate-400 mt-1">
            Provenance: {event.provenance.evidenceId || 'no stored exhibit'} • {event.provenance.sourceLocator || 'no source locator'} • {event.provenance.status}
            {event.provenance.confidence != null ? ` • confidence ${event.provenance.confidence}` : ''}
          </div>
        </div>
      ))}
      {filtered.length === 0 && <div className="text-slate-400 text-center py-4">No timeline events</div>}
      <div className="text-xs text-slate-400 pt-2 border-t border-edge">
        Total events: {events.length} ({edges.length} edges, {events.length - edges.length} entities) • Showing: {filtered.length}
      </div>
      <div className="text-xs text-slate-400">Rows are merged from edge and entity records, sorted by parsed time. Each row names its exhibit and locator.</div>
    </div>
  )
}
