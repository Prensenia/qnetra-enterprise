import { vi } from 'vitest'

/** Router spy object returned by the mocked useRouter(). */
export const router = { push: vi.fn(), replace: vi.fn() }

/** Mutable route params returned by the mocked useParams(). */
export const routeState = { params: /** @type {Record<string, string>} */ ({}) }

/** Spy for the App Router redirect helper. */
export const redirect = vi.fn()

/** Clear the navigation spies and route params before each test. */
export function resetNavigation() {
  router.push.mockReset()
  router.replace.mockReset()
  redirect.mockReset()
  routeState.params = {}
}
