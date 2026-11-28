'use client'
import { useEffect, useRef, useImperativeHandle, forwardRef } from 'react'
import cytoscape from 'cytoscape'
import coseBilkent from 'cytoscape-cose-bilkent'
import { taintByEdge } from '../../lib/taint'

if (typeof window !== 'undefined') {
  try { cytoscape.use(coseBilkent) } catch (e) {}
}

const NODE_COLOR = {
  Victim: '#10b981',
  Bank: '#3b82f6',
  Exchange: '#8b5cf6',
  Mixer: '#ef4444',
  Bridge: '#f97316',
}

// Walk the trail from the victim so the graph draws in the order the money moved
// instead of appearing all at once.
function trailOrder(nodes, edges) {
  const forward = new Map()
  edges.forEach(e => {
    if (!forward.has(e.source)) forward.set(e.source, [])
    forward.get(e.source).push(e.target)
  })
  const start = nodes.find(n => /victim/i.test(String(n.type || '')))?.id || nodes[0]?.id
  const order = []
  const seen = new Set()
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

const GraphCanvas = forwardRef(function GraphCanvas({ nodes, edges, onNodeSelect }, ref) {
  const boxRef = useRef(null)
  const cyRef = useRef(null)
  const rafRef = useRef(null)

  // Real viewport controls: a judge on a 1280px share can zoom and re-fit the
  // trail instead of squinting at a layout that was fitted for a wider pane.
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
        // The dossier must show the finished trail, never a half-drawn frame.
        cy.elements().forEach(el => { el.style('opacity', el.hasClass('qs-clean') ? 0.22 : 1) })
        cy.resize()
      } catch {}
      const png = cy.png({ full: true, scale: 1.5 })
      return png.split(',')[1]
    },
    getCy: () => cyRef.current,
  }))

  useEffect(() => {
    if (!boxRef.current) return
    let cy
    let cancelled = false
    let resizeCleanup = null

    import('cytoscape').then(mod => {
      const cytoscape = mod.default
      if (cancelled || !boxRef.current) return
      try { cytoscape.use(coseBilkent) } catch (e) {}

      const taint = taintByEdge(nodes, edges)
      const elements = [
        ...nodes.map(n => ({ data: { id: n.id, label: n.label || n.id, type: n.type, risk: n.risk_score || 0 } })),
        ...edges.map(e => {
          const ratio = taint.get(e.id) || 0
          return { data: { id: e.id, source: e.source, target: e.target, label: `${Math.round(ratio * 100)}% taint`, amount: e.amount, asset: e.asset, taint: ratio } }
        }),
      ]

      const animate = nodes.length + edges.length <= 120 && !(typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)

      cy = cytoscape({
        container: boxRef.current,
        elements,
        style: [
          {
            selector: 'node',
            style: {
              'background-color': (n) => NODE_COLOR[n.data('type')] || '#6b6579',
              label: 'data(label)',
              color: '#e2e8f0',
              'font-size': 9,
              'text-valign': 'bottom',
              'text-margin-y': 4,
              width: 24,
              height: 24,
              'border-width': 0,
              'border-color': '#ef4444',
              'border-opacity': 0.85,
            },
          },
          { selector: 'edge', style: { width: 2, 'line-color': '#475569', 'target-arrow-shape': 'triangle', 'target-arrow-color': '#475569', label: (e) => (nodes.length > 200 ? '' : e.data('label')), 'font-size': 8, color: '#94a3b8', 'curve-style': 'bezier', 'text-rotation': 'autorotate', 'text-background-color': '#020617', 'text-background-opacity': 0.75, 'text-background-padding': 2 } },
          // Only the tainted flow keeps its colour; everything else drops back so
          // the eye follows the money without the node count changing.
          { selector: '.qs-taint-high', style: { 'line-color': '#ef4444', 'target-arrow-color': '#ef4444', width: 3.5, color: '#fca5a5', 'font-size': 9, 'font-weight': 'bold' } },
          { selector: '.qs-taint-mid', style: { 'line-color': '#f59e0b', 'target-arrow-color': '#f59e0b', width: 3, color: '#fcd34d', 'font-size': 9 } },
          { selector: '.qs-taint-low', style: { 'line-color': '#fb923c', 'target-arrow-color': '#fb923c', width: 2.4, color: '#fdba74' } },
          { selector: '.qs-clean', style: { 'line-color': '#334155', 'target-arrow-color': '#334155', opacity: 0.22, width: 1.2, color: '#475569' } },
          { selector: '.qs-lit', style: { 'line-style': 'dashed', 'line-dash-pattern': [7, 5], 'line-dash-offset': 0 } },
          { selector: '.qs-hot', style: { 'border-width': 5 } },
        ],
        // Run the layout to its final positions before drawing: an animated layout
        // leaves nodes stacked at the origin on slower builds, and every later fit
        // then zooms into that pile.
        layout: { name: 'cose-bilkent', animate: false, idealEdgeLength: 110, nodeRepulsion: 6000 },
      })

      cy.edges().forEach(e => {
        const ratio = Number(e.data('taint')) || 0
        if (ratio >= 0.5) e.addClass('qs-taint-high')
        else if (ratio >= 0.2) e.addClass('qs-taint-mid')
        else if (ratio > 0.02) e.addClass('qs-taint-low')
        else e.addClass('qs-clean')
      })

      cy.on('tap', 'node', evt => onNodeSelect && onNodeSelect(evt.target.id()))
      cy.on('dblclick', 'node', async evt => {
        const id = evt.target.id()
        try {
          const res = await fetch(`/api/hops/${id}`)
          const data = await res.json()
          data.nodes?.forEach(n => { if (cy.getElementById(n.id).empty()) cy.add({ data: { id: n.id, label: n.label || n.id, type: n.type, risk: n.risk_score || 0 } }) })
          data.edges?.forEach(e => { if (cy.getElementById(e.id).empty()) cy.add({ data: { id: e.id, source: e.source, target: e.target, label: `${e.amount} ${e.asset}`, amount: e.amount, asset: e.asset } }) })
          cy.layout({ name: 'cose-bilkent', animate: true }).run()
        } catch {}
      })

      cyRef.current = cy
      const fitTrail = () => { try { cy.resize(); cy.fit(undefined, 45) } catch {} }
      // A judge resizing the window (or a Zoom share changing the pane) must not
      // be left with a trail fitted to the old geometry — refit on every container
      // size change, debounced so dragging a window does not thrash the layout.
      let resizeTimer = null
      const ro = typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            clearTimeout(resizeTimer)
            resizeTimer = setTimeout(() => { if (cy && !cy.destroyed()) fitTrail() }, 120)
          })
        : null
      if (ro && boxRef.current) ro.observe(boxRef.current)
      resizeCleanup = () => {
        clearTimeout(resizeTimer)
        if (ro) ro.disconnect()
      }
      fitTrail()
      setTimeout(fitTrail, 180)
      setTimeout(fitTrail, 700)

      if (!animate) return

      // Staged reveal: nodes light up in trail order, edges fade in behind them,
      // then the chain keeps a slow dash travelling towards the cash-out.
      const order = trailOrder(nodes, edges)
      const position = new Map(order.map((id, i) => [id, i]))
      const revealedAt = new Map()

      cy.nodes().forEach(n => n.style('opacity', 0))
      cy.edges().forEach(e => e.style('opacity', 0))
      cy.nodes().forEach(n => {
        if ((n.data('risk') || 0) >= 85 || /mixer/i.test(String(n.data('type')))) n.addClass('qs-hot')
      })

      const start = performance.now()
      let lastPulse = 0
      let pulseOn = true
      let dash = 0

      const frame = now => {
        if (!cy || cy.destroyed()) return
        const elapsed = now - start
        const shown = Math.min(order.length, Math.floor(elapsed / 230) + 1)

        order.slice(0, shown).forEach(id => {
          const n = cy.getElementById(id)
          if (n.nonempty() && !revealedAt.has(id)) {
            revealedAt.set(id, now)
            n.style('opacity', 1)
          }
          if (n.nonempty() && n.style('opacity') < 1) n.style('opacity', 1)
        })
        cy.edges().forEach(e => {
          const from = position.get(e.data('source'))
          if (from !== undefined && from < shown) {
            e.style('opacity', e.hasClass('qs-clean') ? 0.22 : 1)
            e.addClass('qs-lit')
          }
        })

        if (now - lastPulse > 850) {
          lastPulse = now
          pulseOn = !pulseOn
          cy.nodes('.qs-hot').style({ 'border-width': pulseOn ? 5 : 1, 'border-opacity': pulseOn ? 0.9 : 0.25 })
        }

        dash = (dash + 0.6) % 24
        cy.edges('.qs-lit').style('line-dash-offset', dash)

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
  }, [nodes, edges])

  return (
    <div className="relative w-full h-full min-h-[400px] flex flex-col">
      <div ref={boxRef} className="w-full flex-1 min-h-[320px]" />
      <div className="absolute top-2 right-2 flex flex-col gap-1 z-10">
        <button type="button" onClick={() => zoomBy(1.25)} aria-label="Zoom in" className="w-6 h-6 leading-none bg-panel/90 border border-edge rounded text-slate-200 hover:border-cyan hover:text-cyan text-sm">+</button>
        <button type="button" onClick={() => zoomBy(0.8)} aria-label="Zoom out" className="w-6 h-6 leading-none bg-panel/90 border border-edge rounded text-slate-200 hover:border-cyan hover:text-cyan text-sm">−</button>
        <button type="button" onClick={fitView} aria-label="Fit trail to view" className="w-6 h-6 leading-none bg-panel/90 border border-edge rounded text-slate-200 hover:border-cyan hover:text-cyan text-[9px]">Fit</button>
      </div>
      {/* Legend is a real footer row, not an overlay: it can never sit on top of
          a node or an edge dilution label at any viewport width. */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-2 py-1.5 border-t border-edge bg-panel/80 text-[10px] leading-4 text-slate-300 shrink-0">
        <div className="font-bold text-slate-200">Legend</div>
        <div className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-full bg-emerald-500" /> Victim / Bank</div>
        <div className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-full bg-violet-500" /> FIU-IND VASP</div>
        <div className="flex items-center gap-1"><span className="inline-block w-2 h-2 rounded-full bg-orange-500" /> Bridge / Mixer</div>
        <div className="flex items-center gap-1.5">
          <span className="inline-block w-5 h-0.5 bg-red-500" />
          <span className="inline-block w-5 h-0.5 bg-amber-500" />
          <span>Tainted Path %</span>
        </div>
      </div>
    </div>
  )
})

export default GraphCanvas
