// Colour palette for the fund-flow graph. Cytoscape needs literal colour
// strings, so the palette lives in one place instead of inline in the component.

/** @type {Record<string, string>} */
export const NODE_COLOR = {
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

// Grey for a node type the map does not name.
export const UNKNOWN_NODE_COLOR = '#6b6579'

// Edge, label and border colours used by the canvas styles.
export const GRAPH_COLOR = {
  label: '#e2e8f0',
  border: '#ef4444',
  confirmed: '#10b981',
  alleged: '#f59e0b',
  edge: '#475569',
  edgeLabel: '#94a3b8',
  edgeBackdrop: '#020617',
  confirmedLabel: '#6ee7b7',
  allegedLabel: '#fcd34d',
  dim: '#334155',
  dimLabel: '#475569',
}
