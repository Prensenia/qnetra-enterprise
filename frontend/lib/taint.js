// Proportional taint propagation over a fund-flow trail.
//
// One formula, used by both the graph edge labels and the Risk Inspector's
// tainted-exposure figure: a hop carries `amount x priorRatio` of tainted value,
// and commingling with whatever balance was already sitting in the receiving
// account dilutes it —
//
//   newRatio = (amount x priorRatio) / (preBalance + amount)
//
// `pre_balance` comes from the edge when the trail supplies it. Without it the
// account is treated as holding nothing before receipt, which is the strictest
// reading: the taint does not decay for free.

export const INITIAL_TAINT = 0.6

export function taintByEdge(nodes = [], edges = [], initial = INITIAL_TAINT) {
  const ratio = new Map()
  const victim = nodes.find(n => /victim/i.test(String(n.type || '')))
  const start = victim?.id || nodes[0]?.id
  if (!start) return new Map()

  ratio.set(start, initial)

  const outgoing = new Map()
  edges.forEach(e => {
    if (!outgoing.has(e.source)) outgoing.set(e.source, [])
    outgoing.get(e.source).push(e)
  })

  const taint = new Map()
  const visited = new Set([start])
  let frontier = [start]

  while (frontier.length) {
    const next = []
    frontier.forEach(id => {
      const prior = ratio.has(id) ? ratio.get(id) : initial
      ;(outgoing.get(id) || []).forEach(e => {
        const amount = Number(e.amount) || 0
        const pre = Number(e.pre_balance) || 0
        const carried = amount * prior
        const after = pre + amount > 0 ? carried / (pre + amount) : prior
        taint.set(e.id, after)
        if (!visited.has(e.target)) {
          visited.add(e.target)
          ratio.set(e.target, after)
          next.push(e.target)
        }
      })
    })
    frontier = next
  }

  // Any hop the walk never reached carries no proven taint.
  edges.forEach(e => { if (!taint.has(e.id)) taint.set(e.id, 0) })
  return taint
}

/** Tainted value still crossing the trail, in the asset the trail reports it in. */
export function taintedByAsset(nodes, edges, asset = 'INR') {
  const taint = taintByEdge(nodes, edges)
  return edges.reduce((n, e) => {
    if (String(e.asset) !== asset) return n
    return n + (Number(e.amount) || 0) * (taint.get(e.id) || 0)
  }, 0)
}
