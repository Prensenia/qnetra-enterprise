import { describe, expect, it } from 'vitest'
import Home from '../../app/page'
import { redirect } from '../mocks/navigation.js'

// The root route is a server redirect that sends the visitor to the login screen.
describe('root page', () => {
  // Calling the route handler must redirect to /login.
  it('redirects to /login', () => {
    Home()
    expect(redirect).toHaveBeenCalledWith('/login')
  })
})
