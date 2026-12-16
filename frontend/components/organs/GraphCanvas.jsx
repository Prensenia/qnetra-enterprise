'use client'
import { useEffect, useRef, useImperativeHandle, forwardRef } from 'react'
import cytoscape from 'cytoscape'
import coseBilkent from 'cytoscape-cose-bilkent'
import { toast } from 'sonner'
import { fetchWalletHops } from '../../lib/api'

if (typeof window !== 'undefined') {
  try { cytoscape.use(coseBilkent) } catch (e) {}
}

// Entity type as several sources spell it: the seed data uses BankAccount / UPI /
// VASPExchange, the Neo4j fallback uses VICTIM / BANK / WALLET. One lowercase
// lookup means a live graph is never drawn entirely grey.
/** @type {Record<string, string>} */
const NODE_COLOR = {
  victim: '#10b981',
  bank: '#3b82f6',
  bankaccount: '#3b82f6',
  upi: '#3b82f6',
  exchange: '#8b5cf6',
  vaspexchange: '#8b5cf6',
  wallet: '#22d3ee',
  cryptowallet: '#22d3ee',
  mixer: '#ef4444',
  sanctionedcluster: '#ef4444',
  bridge: '#f97316',
}

/** @param {unknown} type @returns {string} */
const colorFor = type => NODE_COLOR[String(type || '').toLowerCase()] || '#6b6579'

/** @type {Array<[string, string]>} */
const LEGEND = [
  ['Victim', 'victim'],
  ['Bank / UPI', 'bank'],
  ['VASP / exchange', 'exchange'],
  ['Wallet', 'wallet'],
  ['Bridge', 'bridge'],
  ['Mixer', 'mixer'],
]

// One short label for the provenance the server sent with a node or edge.
/** @param {{ verification_status?: string, evidence_id?: string, hop?: number | string } | null | undefined} item @returns {string} */
const provenanceLabel = item => {
  const status = item?.verification_status || 'alleged'
  const exhibit = item?.evidence_id ? `ev ${String(item.evidence_id).slice(0, 8)}` : 'no exhibit'
  const hop = Number.isFinite(Number(item?.hop)) ? ` · hop ${Number(item?.hop)}` : ''
  return `${status} · ${exhibit}${hop}`
}

// Walk the trail from the victim so the graph draws in the order the money moved
// instead of appearing all at once.
/**
 * @param {GraphNode[]} nodes
 * @param {GraphEdge[]} edges
 * @returns {string[]}
 */
function trailOrder(nodes, edges) {
  /** @type {Map<string, string[]>} */
  const forward = new Map()
  edges.forEach(e => {
    if (!forward.has(e.source)) forward.set(e.source, [])
    forward.get(e.source)?.push(e.target)
  })
  const start = nodes.find(n => /victim/i.test(String(n.type || '')))?.id || nodes[0]?.id
  /** @type {string[]} */
  const order = []
  /** @type {Set<string>} */
  const seen = new Set()
  /** @param {string | undefined} id */
  const walk = id => {
    if (!id || seen.has(id)) return
    seen.add(id)
    order.push(id)
    ;(forward.get(id) || []).forEach(walk)
  }
  walk(start)
  nodes.forEach(n => { if (!seen.has(n.id)) order.push(n.id) })
  return order
}

/**
 * @typedef {Object} GraphNode
 * @property {string} id
 * @property {string} [label]
 * @property {string} [type]
 * @property {string} [verification_status]
 * @property {string} [evidence_id]
 * @property {number} [hop]
 *
 * @typedef {Object} GraphEdge
 * @property {string} id
 * @property {string} source
 * @property {string} target
 * @property {number|string} [amount]
 * @property {string} [asset]
 * @property {string} [verification_status]
 * @property {string} [evidence_id]
 * @property {number} [hop]
 */

const GraphCanvas = forwardRef(
  /**
   * @param {{ nodes: GraphNode[], edges: GraphEdge[], onNodeSelect?: (id: string) => void, selectedId?: string|null }} props
   * @param {import('react').ForwardedRef<{ getSnapshotBase64: () => string|null, getCy: () => import('cytoscape').Core|null }>} ref
   */
  function GraphCanvas(props, ref) {
  const { nodes, edges, onNodeSelect, selectedId } = props
  const boxRef = useRef(/** @type {HTMLDivElement | null} */ (null))
  const cyRef = useRef(/** @type {import('cytoscape').Core | null} */ (null))
  const rafRef = useRef(/** @type {number | null} */ (null))

  /** @param {number} factor */
  const zoomBy = factor => {
    const cy = cyRef.current
    if (!cy) return
    try { cy.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } }) } catch {}
  }
  const fitView = () => {
    const cy = cyRef.current
    if (!cy) return
    try { cy.resize(); cy.fit(undefined, 45) } catch {}
  }

  useImperativeHandle(ref, () => ({
    getSnapshotBase64: () => {
      const cy = cyRef.current
      if (!cy) return null
      try {
        cy.elements().forEach(el => { el.style('opacity', el.hasClass('qs-dim') ? 0.22 : 1) })
        cy.resize()
      } catch {}
      const png = cy.png({ full: true, scale: 1.5 })
      return png.split(',')[1]
    },
    getCy: () => cyRef.current,
  }))

  useEffect(() => {
    if (!boxRef.current) return
    /** @type {import('cytoscape').Core | undefined} */
    let cy
    let cancelled = false
    /** @type {(() => void) | null} */
    let resizeCleanup = null

    import('cytoscape').then(mod => {
      const cytoscape = mod.default
      if (cancelled || !boxRef.current) return
      try { cytoscape.use(coseBilkent) } catch (e) {}

      const elements = [
        ...nodes.map(n => ({
          data: {
            id: n.id,
            label: n.label || n.id,
            type: n.type,
            verify: n.verification_status || 'alleged',
            evidence: n.evidence_id || '',
            hop: n.hop,
          },
        })),
        ...edges.map(e => ({
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
            label: nodes.length > 200 ? '' : provenanceLabel(e),
            amount: e.amount,
            asset: e.asset,
            verify: e.verification_status || 'alleged',
            evidence: e.evidence_id || '',
            hop: e.hop,
          },
        })),
      ]

      const animate = nodes.length + edges.length <= 120 && !(typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)

      cy = cytoscape({
        container: boxRef.current,
        elements,
        style: [
          {
            selector: 'node',
            style: {
              'background-color': (n) => colorFor(n.data('type')),
              label: 'data(label)',
              color: '#e2e8f0',
              // A 360 px canvas clips an unwrapped label, so names wrap inside
              // a bounded box instead of running past the edge.
              'text-wrap': 'wrap',
              'text-max-width': '90px',
              'text-overflow-wrap': 'anywhere',
              'font-size': 10,
              'text-valign': 'bottom',
              'text-margin-y': 4,
              width: 24,
              height: 24,
              'border-width': 0,
              'border-color': '#ef4444',
              'border-opacity': 0.85,
            },
          },
          { selector: 'node[verify = "confirmed"]', style: { 'border-width': 3, 'border-color': '#10b981' } },
          { selector: 'node[verify = "alleged"]', style: { 'border-width': 2, 'border-color': '#f59e0b', 'border-style': 'dashed' } },
          { selector: 'edge', style: { width: 2, 'line-color': '#475569', 'target-arrow-shape': 'triangle', 'target-arrow-color': '#475569', label: 'data(label)', 'font-size': 9, color: '#94a3b8', 'curve-style': 'bezier', 'text-rotation': 'autorotate', 'text-background-color': '#020617', 'text-background-opacity': 0.75, 'text-background-padding': '2px' } },
          { selector: 'edge[verify = "confirmed"]', style: { 'line-color': '#10b981', 'target-arrow-color': '#10b981', color: '#6ee7b7' } },
          { selector: 'edge[verify = "alleged"]', style: { 'line-color': '#f59e0b', 'target-arrow-color': '#f59e0b', color: '#fcd34d', 'line-style': 'dashed' } },
          { selector: '.qs-dim', style: { 'line-color': '#334155', 'target-arrow-color': '#334155', opacity: 0.22, width: 1.2, color: '#475569' } },
          { selector: '.qs-lit', style: { 'line-style': 'dashed', 'line-dash-pattern': [7, 5], 'line-dash-offset': 0 } },
        ],
        // The cose-bilkent extra options are not in cytoscape's base layout type.
        layout: /** @type {import('cytoscape').LayoutOptions} */ (/** @type {unknown} */ ({ name: 'cose-bilkent', idealEdgeLength: 110, nodeRepulsion: 6000 })),
      })

      const core = cy


      core.on('tap', 'node', evt => onNodeSelect && onNodeSelect(evt.target.id()))
      core.on('dblclick', 'node', async evt => {
        const id = evt.target.id()
        try {
          const data = await fetchWalletHops(id)
          if (!data.nodes?.length) {
            toast('No further hops recorded for this identifier')
            return
          }
          let added = 0
          data.nodes?.forEach((/** @type {GraphNode} */ n) => {
            if (core.getElementById(n.id).empty()) {
              core.add({ data: { id: n.id, label: n.label || n.id, type: n.type, verify: n.verification_status || 'alleged', evidence: n.evidence_id || '', hop: n.hop } })
              added += 1
            }
          })
          data.edges?.forEach((/** @type {GraphEdge} */ e) => {
            if (core.getElementById(e.id).empty()) {
              core.add({ data: { id: e.id, source: e.source, target: e.target, label: provenanceLabel(e), amount: e.amount, asset: e.asset, verify: e.verification_status || 'alleged', evidence: e.evidence_id || '', hop: e.hop } })
              added += 1
            }
          })
          if (!added) { toast('No further hops recorded for this identifier'); return }
          core.layout(/** @type {import('cytoscape').LayoutOptions} */ (/** @type {unknown} */ ({ name: 'cose-bilkent', animate: true }))).run()
          toast.success(`${added} additional element${added === 1 ? '' : 's'} loaded`)
        } catch (err) {
          toast.error(`Could not expand this node — ${String(err instanceof Error ? err.message : err).slice(0, 90)}`)
        }
      })

      cyRef.current = cy
      const fitTrail = () => { try { core.resize(); core.fit(undefined, 45) } catch {} }
      /** @type {ReturnType<typeof setTimeout> | null} */
      let resizeTimer = null
      const ro = typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            if (resizeTimer) clearTimeout(resizeTimer)
            resizeTimer = setTimeout(() => { if (core && !core.destroyed()) fitTrail() }, 120)
          })
        : null
      if (ro && boxRef.current) ro.observe(boxRef.current)
      resizeCleanup = () => {
        if (resizeTimer) clearTimeout(resizeTimer)
        if (ro) ro.disconnect()
      }
      fitTrail()
      setTimeout(fitTrail, 180)
      setTimeout(fitTrail, 700)

      if (!animate) return

      const order = trailOrder(nodes, edges)
      const position = new Map(order.map((id, i) => [id, i]))
      const revealedAt = new Map()
      const revealMs = order.length * 230
      const endAt = revealMs + 1500

      core.nodes().forEach(n => { n.style('opacity', 0) })
      core.edges().forEach(e => { e.style('opacity', 0) })

      const start = performance.now()
      let dash = 0

      /** @param {number} now */
      const frame = now => {
        if (!cy || core.destroyed()) return
        const elapsed = now - start
        const shown = Math.min(order.length, Math.floor(elapsed / 230) + 1)

        order.slice(0, shown).forEach(id => {
          const n = core.getElementById(id)
          if (n.nonempty() && !revealedAt.has(id)) {
            revealedAt.set(id, now)
            n.style('opacity', 1)
          }
          if (n.nonempty() && Number(n.style('opacity')) < 1) n.style('opacity', 1)
        })
        core.edges().forEach(e => {
          const from = position.get(e.data('source'))
          if (from !== undefined && from < shown) {
            e.style('opacity', 1)
            e.addClass('qs-lit')
          }
        })

        dash = (dash + 0.6) % 24
        core.edges('.qs-lit').style('line-dash-offset', dash)

        if (elapsed >= endAt) {
          rafRef.current = null
          return
        }
        rafRef.current = requestAnimationFrame(frame)
      }
      rafRef.current = requestAnimationFrame(frame)
    })

    return () => {
      cancelled = true
      if (resizeCleanup) resizeCleanup()
      if (rafRef.current) cancelAnimationFrame(rafRef.current)
      rafRef.current = null
      cyRef.current = null
      if (cy) cy.destroy()
    }
  }, [nodes, edges, onNodeSelect])

  return (
    <div className="relative w-full h-full min-h-[400px] flex flex-col">
      {nodes.length > 0 && (
        <label className="px-2 pt-1 pb-1 text-xs text-slate-400 flex items-center gap-2 shrink-0">
          <span>Entities</span>
          <select
            value={selectedId || ''}
            onChange={e => e.target.value && onNodeSelect && onNodeSelect(e.target.value)}
            className="bg-obsidian border border-edge rounded px-2 py-0.5 text-xs text-slate-200 max-w-[60%]"
            aria-label="Select a graph entity to inspect"
          >
            <option value="">Select an entity…</option>
            {nodes.map(n => (
              <option key={n.id} value={n.id}>{n.label || n.id} — {n.type} — {provenanceLabel(n)}</option>
            ))}
          </select>
        </label>
      )}
      <div ref={boxRef} className="w-full flex-1 min-h-[320px]" />
      <div className="absolute top-2 right-2 flex flex-col gap-1 z-10">
        <button type="button" onClick={() => zoomBy(1.25)} aria-label="Zoom in" className="w-6 h-6 leading-none bg-panel/90 border border-edge rounded text-slate-200 hover:border-cyan hover:text-cyan text-sm">+</button>
        <button type="button" onClick={() => zoomBy(0.8)} aria-label="Zoom out" className="w-6 h-6 leading-none bg-panel/90 border border-edge rounded text-slate-200 hover:border-cyan hover:text-cyan text-sm">−</button>
        <button type="button" onClick={fitView} aria-label="Fit trail to view" className="w-6 h-6 leading-none bg-panel/90 border border-edge rounded text-slate-200 hover:border-cyan hover:text-cyan text-[9px]">Fit</button>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-2 py-1.5 border-t border-edge bg-panel/80 text-xs leading-4 text-slate-300 shrink-0">
        <div className="font-bold text-slate-200">Legend</div>
        {LEGEND.map(([label, key]) => (
          <div key={key} className="flex items-center gap-1">
            <span className="inline-block w-2 h-2 rounded-full" style={{ backgroundColor: colorFor(key) }} /> {label}
          </div>
        ))}
        <div className="flex items-center gap-1.5">
          <span className="inline-block w-5 h-0.5 bg-emerald-500" /> confirmed
          <span className="inline-block w-5 h-0.5 bg-amber-500" /> alleged
        </div>
      </div>
    </div>
  )
})

export default GraphCanvas
