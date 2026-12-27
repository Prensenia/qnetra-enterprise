import { vi } from 'vitest'

/** Mocked API client functions shared by page tests. */
export const LOGIN_TIMEOUT_MS = 90000
export const api = vi.fn()
export const fetchWalletHops = vi.fn()
export const fetchWalletRisk = vi.fn()
export const fetchCasePersons = vi.fn()
export const fetchCaseCashoutHops = vi.fn()
export const createCasePerson = vi.fn()
export const updateCasePerson = vi.fn()
export const deleteCasePerson = vi.fn()
export const createCaseCashoutHop = vi.fn()
export const updateCaseCashoutHop = vi.fn()
export const deleteCaseCashoutHop = vi.fn()
export const fetchGraphAnalytics = vi.fn()
export const fetchAgentAnalysis = vi.fn()
export const fetchOnchainTransfers = vi.fn()
export const calculateDilution = vi.fn()
export const correlateP2P = vi.fn()
export const exportBsaPdf = vi.fn()
export const downloadEvidence = vi.fn()
export const demoLogin = vi.fn()
export const demoLoginEnabled = vi.fn(() => Promise.resolve(false))
export const fetchCaseAuditTrail = vi.fn()
export const uploadForm = vi.fn()
export const fetchCitizenCase = vi.fn()
export const createCitizenCase = vi.fn()

/** Return the server detail text, or a status fallback, like the real client. */
/** @param {string} body @param {number} status @returns {string} */
export function errorDetail(body, status) {
  return body || `HTTP ${status}`
}

/** True only when the backend could not be reached (network failure). */
/** @param {unknown} err @returns {boolean} */
export function isBackendUnreachable(err) {
  return err instanceof TypeError
}

/** Clear every mocked API function between tests. */
export function resetApiMocks() {
  for (const fn of [
    api,
    fetchWalletHops,
    fetchWalletRisk,
    fetchCasePersons,
    fetchCaseCashoutHops,
    createCasePerson,
    updateCasePerson,
    deleteCasePerson,
    createCaseCashoutHop,
    updateCaseCashoutHop,
    deleteCaseCashoutHop,
    fetchGraphAnalytics,
    fetchAgentAnalysis,
    fetchOnchainTransfers,
    calculateDilution,
    correlateP2P,
    exportBsaPdf,
    downloadEvidence,
    demoLogin,
    demoLoginEnabled,
    fetchCaseAuditTrail,
    uploadForm,
    fetchCitizenCase,
    createCitizenCase,
  ]) {
    fn.mockReset()
  }
  demoLoginEnabled.mockResolvedValue(false)
}
