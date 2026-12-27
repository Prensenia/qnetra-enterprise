'use client'
import { useEffect, useState } from 'react'

// Follow the 640 px breakpoint so a phone gets stacked record cards instead of
// a side-scrolling table, with row actions kept on screen.
/** @returns {boolean} */
export function useNarrowScreen() {
  const [narrow, setNarrow] = useState(false)
  useEffect(() => {
    const query = window.matchMedia('(max-width: 639px)')
    /** @param {MediaQueryListEvent | MediaQueryList} event */
    const update = event => setNarrow(Boolean(event.matches))
    update(query)
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])
  return narrow
}
