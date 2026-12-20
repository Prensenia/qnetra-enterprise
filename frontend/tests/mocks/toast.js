import { vi } from 'vitest'

/** Toast spy object returned by the mocked sonner module. */
export const toast = {
  success: vi.fn(),
  error: vi.fn(),
  warning: vi.fn(),
  info: vi.fn(),
  message: vi.fn(),
}
