'use client'

/**
 * Graph intelligence for one case, computed by the server from the case graph:
 * clusters, centrality, choke point, shortest cash-out path and patterns.
 * Nothing here is invented in the browser; a missing field says so.
 */

/**
 * @typedef {{ node?: string, type?: string, betweenness?: number }} ChokePoint
 * @typedef {{ node: string, betweenness: number, degree: number, type?: string }} CentralityRow
 * @typedef {{ id?: string, size?: number, edges?: number, types?: string[] }} ClusterRow
 * @typedef {{ rule?: string, title?: string, description?: string, evidence?: unknown[] }} PatternRow
 * @typedef {{ node_count?: number, edge_count?: number, clusters?: ClusterRow[], cluster_count?: number, centrality?: CentralityRow[], choke_point?: ChokePoint | null, shortest_cashout_path?: string[], patterns?: PatternRow[], source?: string }} GraphAnalytics
 */

/** @param {string[]} path @returns {string} */
function pathText(path) {
  return path.length ? path.join(' → ') : 'no cash-out path from the source node'
}

/** @param {{ analytics?: GraphAnalytics | null }} props */
export default function GraphIntelligence({ analytics }) {
  // The page is already in its ready state when this renders, so a missing
  // object means the analytics request failed; say so instead of loading forever.
  if (!analytics) return <div className="text-xs text-amber-300">Graph intelligence is not available for this case.</div>
  const clusters = Array.isArray(analytics.clusters) ? analytics.clusters : []
  const centrality = Array.isArray(analytics.centrality) ? analytics.centrality : []
  const patterns = Array.isArray(analytics.patterns) ? analytics.patterns : []
  const choke = analytics.choke_point || null
  const path = Array.isArray(analytics.shortest_cashout_path) ? analytics.shortest_cashout_path : []

  return (
    <div className="space-y-2 text-xs">
      <p className="text-slate-400">
        Computed from this case&apos;s stored graph ({Number(analytics.node_count) || 0} nodes, {Number(analytics.edge_count) || 0} edges): connected-component clusters, betweenness centrality, shortest path to a cash-out node and deterministic patterns.
      </p>
      <div>
        <div className="text-slate-400">Choke point</div>
        <div className="text-slate-200 break-all">
          {choke?.node ? `${choke.node} (${choke.type || 'NODE'}, betweenness ${choke.betweenness ?? 0})` : 'no node could be ranked'}
        </div>
      </div>
      <div>
        <div className="text-slate-400">Shortest trail to cash-out node</div>
        <div className="text-slate-200 break-all">{pathText(path)}</div>
      </div>
      <div>
        <div className="text-slate-400">Clusters: {Number(analytics.cluster_count) || clusters.length}</div>
        <div className="text-slate-300 space-y-0.5">
          {clusters.slice(0, 3).map((cluster, index) => (
            <div key={cluster.id || index} className="break-words">
              {cluster.id || `cluster_${index + 1}`} — {cluster.size} node(s), {cluster.edges} edge(s){(cluster.types || []).length ? `, types: ${(cluster.types || []).join(', ')}` : ''}
            </div>
          ))}
          {clusters.length === 0 && <div>none</div>}
        </div>
      </div>
      <div>
        <div className="text-slate-400">Patterns</div>
        <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
          {patterns.length === 0 && <li>No pattern rule fired on this graph.</li>}
          {patterns.map((pattern, index) => (
            <li key={`${pattern.rule || index}`} className="break-words">
              <span className="text-slate-200">{pattern.title || pattern.rule}</span> — {pattern.description}
            </li>
          ))}
        </ul>
      </div>
      {centrality.length > 0 && (
        <div>
          <div className="text-slate-400">Top centrality</div>
          <div className="space-y-0.5 text-slate-300">
            {centrality.slice(0, 4).map(row => (
              <div key={row.node} className="break-all">
                {row.node} — betweenness {row.betweenness} · degree {row.degree}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
