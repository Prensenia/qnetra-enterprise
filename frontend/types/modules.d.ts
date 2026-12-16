// Minimal typings for packages that ship no TypeScript declarations.
declare module 'papaparse' {
  export interface ParseConfig {
    header?: boolean
    skipEmptyLines?: boolean | 'greedy'
    dynamicTyping?: boolean
    transformHeader?: (header: string) => string
  }
  export interface ParseResult<T> {
    data: T[]
    errors?: unknown[]
  }
  export function parse<T = Record<string, string>>(input: string, config?: ParseConfig): ParseResult<T>
  const Papa: { parse: typeof parse }
  export default Papa
}

declare module 'cytoscape-cose-bilkent' {
  import type { Ext } from 'cytoscape'
  const ext: Ext
  export default ext
}
