import { afterEach, beforeEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import { resetNavigation } from './mocks/navigation.js'
import { resetApiMocks } from './mocks/api.js'

// Shared shape of the next/navigation module for every page test.
vi.mock('next/navigation', async () => {
  const nav = await import('./mocks/navigation.js')
  return {
    useRouter: () => nav.router,
    useParams: () => nav.routeState.params,
    usePathname: () => '/',
    redirect: nav.redirect,
  }
})

// Toast calls are side effects only; page tests do not show them.
vi.mock('sonner', async () => {
  const toastModule = await import('./mocks/toast.js')
  return { toast: toastModule.toast }
})

// jsdom has no layout, media queries or speech engine.
if (typeof window !== 'undefined') {
  if (!window.matchMedia) {
    window.matchMedia = () => /** @type {MediaQueryList} */ ({
      matches: false,
      media: '',
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    })
  }
  if (!window.scrollTo) window.scrollTo = () => {}
  window.fetch = vi.fn(() => Promise.resolve(/** @type {Response} */ ({
    ok: true,
    status: 200,
    json: async () => ({}),
    text: async () => '{}',
  })))
}

// Remove mounted trees and reset spies between tests.
beforeEach(() => {
  resetNavigation()
  resetApiMocks()
})

afterEach(() => cleanup())
