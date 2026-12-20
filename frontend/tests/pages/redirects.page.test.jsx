import { describe, expect, it } from 'vitest'
import RegisterPage from '../../app/register/page'
import LegacyDashboard from '../../app/dashboard/page'
import LegacySettings from '../../app/settings/api-keys/page'
import LegacyVasp from '../../app/vasp-directory/page'
import LegacyInvestigate from '../../app/investigate/[caseId]/page'
import { router, routeState } from '../mocks/navigation.js'
import { renderPage } from './helpers.js'

// Legacy routes keep old bookmarks working by replacing the path on mount.
describe('legacy redirect pages', () => {
  // Each old route must land on its current page.
  it.each([
    ['register', RegisterPage, '/login'],
    ['dashboard', LegacyDashboard, '/officer/dashboard'],
    ['settings api-keys', LegacySettings, '/officer/settings/api-keys'],
    ['vasp directory', LegacyVasp, '/officer/vasp-directory'],
  ])('redirects %s to its current route', (name, Page, target) => {
    renderPage(<Page />)
    expect(router.replace).toHaveBeenCalledWith(target)
  })

  // The old investigate route carries the case id into the new path.
  it('redirects legacy investigate with the case id', () => {
    routeState.params = { caseId: 'CYB-1' }
    renderPage(<LegacyInvestigate />)
    expect(router.replace).toHaveBeenCalledWith('/officer/investigate/CYB-1')
  })
})
