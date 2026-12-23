import { describe, expect, it, vi } from 'vitest'
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import LoginPage from '../../app/login/page'
import { DemoModeProvider } from '../../context/DemoModeContext'
import DemoOverlay from '../../components/DemoOverlay'
import { api, demoLogin, demoLoginEnabled } from '../mocks/api.js'
import { router } from '../mocks/navigation.js'
import { toast } from '../mocks/toast.js'
import { renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// Login page renders the auth card and sends the user to the right portal.
describe('login page', () => {
  // The page shows its heading and sign-in controls; demo buttons wait for the server.
  it('renders the sign-in form and hides demo buttons until enabled', async () => {
    demoLoginEnabled.mockResolvedValue(false)
    renderPage(<LoginPage />)
    expect(screen.getByRole('heading', { name: /Fiat-to-Crypto Fund-Flow Tracing/ })).toBeTruthy()
    expect(screen.getByPlaceholderText('Email')).toBeTruthy()
    expect(screen.getByPlaceholderText('Password')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Sign In' }).length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull()
    await waitFor(() => expect(demoLoginEnabled).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull()
  })

  // A deployment with demo sign-in on still shows the demo block.
  it('shows the demo block when the server says it is enabled', async () => {
    demoLoginEnabled.mockResolvedValue(true)
    renderPage(<LoginPage />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeTruthy())
  })

  // The sandbox chip stays off on a live login page and shows only for a sandbox.
  it('shows the sandbox chip on login only when the deployment is a sandbox', async () => {
    demoLoginEnabled.mockResolvedValue(false)
    const live = renderPage(<DemoModeProvider><LoginPage /><DemoOverlay /></DemoModeProvider>)
    await waitFor(() => expect(demoLoginEnabled).toHaveBeenCalled())
    expect(screen.queryByText('SANDBOX DATASET')).toBeNull()
    live.unmount()
    demoLoginEnabled.mockResolvedValue(true)
    renderPage(<DemoModeProvider><LoginPage /><DemoOverlay /></DemoModeProvider>)
    await waitFor(() => expect(screen.getByText('SANDBOX DATASET')).toBeTruthy())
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

  // A cold backend answers after it wakes: sign-in passes the long timeout and
  // a slow response still signs in instead of taking the unreachable path.
  it('signs in after a slow response with the long login timeout', async () => {
    /** @type {(res: unknown) => void} */
    let resolve = () => {}
    api.mockReturnValue(new Promise(r => { resolve = r }))
    renderPage(<LoginPage />)
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'citizen@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'secret123' } })
    const submit = screen.getAllByRole('button', { name: 'Sign In' })
    fireEvent.click(submit[submit.length - 1])
    expect(api).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({ method: 'POST', timeoutMs: 90000 }))
    resolve({ access_token: 't', role: 'Citizen', email: 'citizen@test.in', name: 'Citizen' })
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/citizen/helpdesk'))
    expect(api).toHaveBeenCalledTimes(1)
    expect(toast.error).not.toHaveBeenCalled()
  })

  // A wait longer than 4 seconds shows the waking hint under the button.
  it('shows a waking-up hint when sign-in takes longer than 4 seconds', async () => {
    vi.useFakeTimers()
    try {
      /** @type {(res: unknown) => void} */
      let resolve = () => {}
      api.mockReturnValue(new Promise(r => { resolve = r }))
      renderPage(<LoginPage />)
      fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'citizen@test.in' } })
      fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'secret123' } })
      const submit = screen.getAllByRole('button', { name: 'Sign In' })
      fireEvent.click(submit[submit.length - 1])
      expect(screen.queryByRole('button', { name: 'Server is waking up…' })).toBeNull()
      await act(async () => { vi.advanceTimersByTime(4000) })
      expect(screen.getByRole('button', { name: 'Server is waking up…' })).toBeTruthy()
      expect(screen.getByText(/server is starting after a quiet period/i)).toBeTruthy()
      await act(async () => { resolve({ access_token: 't', role: 'Citizen', email: 'citizen@test.in', name: 'Citizen' }) })
    } finally {
      vi.useRealTimers()
    }
  })

  // Registration hits the same cold start, so it passes the same long timeout.
  it('uses the long timeout for registration', async () => {
    api.mockResolvedValue({ access_token: 't', role: 'Citizen', email: 'new@test.in' })
    renderPage(<LoginPage />)
    fireEvent.click(screen.getByRole('button', { name: 'Create New Account' }))
    fireEvent.change(screen.getByPlaceholderText('Name'), { target: { value: 'New Citizen' } })
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'new@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'secret123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create Account' }))
    await waitFor(() => expect(api).toHaveBeenCalledWith('/api/v1/auth/register', expect.objectContaining({ method: 'POST', timeoutMs: 90000 })))
  })

  // Demo access signs in through the server route, never a local password.
  it('uses the server demo login and routes a citizen to the helpdesk', async () => {
    demoLoginEnabled.mockResolvedValue(true)
    demoLogin.mockResolvedValue({ access_token: 't', role: 'Citizen', email: 'victim.demo@citizen.in', name: 'Citizen' })
    renderPage(<LoginPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Demo: Citizen (Victim)' }))
    await waitFor(() => expect(demoLogin).toHaveBeenCalledWith('victim.demo@citizen.in'))
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/citizen/helpdesk'))
  })
})
