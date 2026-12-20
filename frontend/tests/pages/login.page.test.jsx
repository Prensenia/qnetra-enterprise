import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import LoginPage from '../../app/login/page'
import { api, demoLogin } from '../mocks/api.js'
import { router } from '../mocks/navigation.js'
import { toast } from '../mocks/toast.js'
import { renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// Login page renders the auth card and sends the user to the right portal.
describe('login page', () => {
  // The page shows its heading, sign-in controls and server demo buttons.
  it('renders the sign-in form and demo access buttons', () => {
    renderPage(<LoginPage />)
    expect(screen.getByRole('heading', { name: /Fiat-to-Crypto Fund-Flow Tracing/ })).toBeTruthy()
    expect(screen.getByPlaceholderText('Email')).toBeTruthy()
    expect(screen.getByPlaceholderText('Password')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Sign In' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeTruthy()
  })

  // While the request is open the submit button shows progress, then the router moves.
  it('shows the pending state and routes after a successful login', async () => {
    /** @type {(res: unknown) => void} */
    let resolve = () => {}
    api.mockReturnValue(new Promise(r => { resolve = r }))
    renderPage(<LoginPage />)
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'officer@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'secret123' } })
    const submit = screen.getAllByRole('button', { name: 'Sign In' })
    fireEvent.click(submit[submit.length - 1])
    expect(screen.getByRole('button', { name: 'Signing in…' })).toBeTruthy()
    resolve({ access_token: 't', role: 'Lead Investigator', email: 'officer@test.in', name: 'Test' })
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/officer/dashboard'))
  })

  // A rejected credential shows the login error and keeps the user on the page.
  it('shows an error toast when login fails', async () => {
    api.mockRejectedValue(new Error('HTTP 401'))
    renderPage(<LoginPage />)
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'wrong@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'bad' } })
    const submit = screen.getAllByRole('button', { name: 'Sign In' })
    fireEvent.click(submit[submit.length - 1])
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Login failed — check the email and password'))
    expect(router.push).not.toHaveBeenCalled()
  })

  // Demo access signs in through the server route, never a local password.
  it('uses the server demo login and routes a citizen to the helpdesk', async () => {
    demoLogin.mockResolvedValue({ access_token: 't', role: 'Citizen', email: 'victim.demo@citizen.in', name: 'Citizen' })
    renderPage(<LoginPage />)
    fireEvent.click(screen.getByRole('button', { name: 'Demo: Citizen (Victim)' }))
    await waitFor(() => expect(demoLogin).toHaveBeenCalledWith('victim.demo@citizen.in'))
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/citizen/helpdesk'))
  })
})
