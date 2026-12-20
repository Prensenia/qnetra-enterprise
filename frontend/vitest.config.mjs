import { defineConfig } from 'vitest/config'

// Page tests render React components in jsdom; plain unit tests also run here.
// JSX uses the automatic runtime so components do not import React.
export default defineConfig({
  oxc: { jsx: 'react-jsx' },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.js'],
  },
})
