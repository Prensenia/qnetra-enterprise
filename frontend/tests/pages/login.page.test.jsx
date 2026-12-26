import { describe, expect, it, vi } from 'vitest'
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import LoginPage from '../../app/login/page'
import { DemoModeProvider } from '../../context/DemoModeContext'
import DemoOverlay from '../../components/DemoOverlay'
import { api, demoLogin, demoLoginEnabled } from '../mocks/api.js'
import { router } from '../mocks/navigation.js'
import { toast } from '../mocks/toast.js'
import { clearBrowserStorage, renderPage } from './helpers.js'

vi.mock('../../lib/api', async () => await import('../mocks/api.js'))

// Login page renders the auth card and sends the user to the right portal.
describe('login page', () => {
  // The page shows its heading and sign-in controls; demo buttons wait for the server.
  it('renders the sign-in form and hides demo buttons until enabled', async () => {
    demoLoginEnabled.mockResolvedValue(false)
    renderPage(<LoginPage />)
    expect(screen.getByRole('heading', { name: /Cyber fraud help and fund-flow tracing/ })).toBeTruthy()
    expect(screen.getByPlaceholderText('Email')).toBeTruthy()
    expect(screen.getByPlaceholderText('Password')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Sign In' }).length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull()
    await waitFor(() => expect(demoLoginEnabled).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull()
  })

  // The LIVE/DEMO switch shows the demo block only in DEMO mode and hides it again.
  it('toggles LIVE and DEMO mode with one switch', async () => {
    demoLoginEnabled.mockResolvedValue(true)
    renderPage(<LoginPage />)
    const toggle = await screen.findByRole('switch', { name: 'Toggle between LIVE and DEMO mode' })
    expect(toggle.getAttribute('aria-checked')).toBe('false')
    await waitFor(() => expect(demoLoginEnabled).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull()
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-checked')).toBe('true')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeTruthy())
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-checked')).toBe('false')
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull())
  })

  // A server with demo sign-in off gets no demo controls or dead buttons.
  it('hides demo controls when the server switch is off', async () => {
    demoLoginEnabled.mockResolvedValue(false)
    renderPage(<LoginPage />)
    await waitFor(() => expect(demoLoginEnabled).toHaveBeenCalled())
    expect(screen.queryByRole('switch', { name: 'Toggle between LIVE and DEMO mode' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Demo: Citizen (Victim)' })).toBeNull()
  })

  // Losing availability while in demo view must not remove the way back out.
  it('keeps Exit demo available when the server disables demo mode', async () => {
    demoLoginEnabled.mockResolvedValueOnce(true).mockResolvedValueOnce(false)
    renderPage(<LoginPage />)
    const toggle = await screen.findByRole('switch', { name: 'Toggle between LIVE and DEMO mode' })
    fireEvent.click(toggle)
    expect(await screen.findByText(/Demo mode is off on this server/i)).toBeTruthy()
    expect(screen.getByRole('switch', { name: 'Toggle between LIVE and DEMO mode' }).textContent).toBe('Exit demo')
    fireEvent.click(toggle)
    expect(screen.queryByText(/Demo mode is off on this server/i)).toBeNull()
    expect(sessionStorage.getItem('qnetra_demo_mode')).toBe('')
  })

  // The sandbox chip stays off in LIVE mode and shows after switching to DEMO.
  it('shows the sandbox chip only after switching to DEMO mode', async () => {
    clearBrowserStorage()
    demoLoginEnabled.mockResolvedValue(true)
    renderPage(<DemoModeProvider><LoginPage /><DemoOverlay /></DemoModeProvider>)
    expect(screen.queryByText('SANDBOX DATASET')).toBeNull()
    fireEvent.click(await screen.findByRole('switch', { name: 'Toggle between LIVE and DEMO mode' }))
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

  // A 401 is the real login answer; it must not be retried on the second path.
  it('does not send the same wrong password to the second login path', async () => {
    const denied = Object.assign(new Error('Invalid credentials'), { status: 401 })
    api.mockRejectedValue(denied)
    renderPage(<LoginPage />)
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'wrong@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'bad' } })
    const submit = screen.getAllByRole('button', { name: 'Sign In' })
    fireEvent.click(submit[submit.length - 1])
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Login failed — check the email and password'))
    expect(api).toHaveBeenCalledTimes(1)
  })

  // A lockout shows the server's wait time instead of a wrong-password message.
  it('shows the throttle message when the server answers 429', async () => {
    const locked = Object.assign(new Error('Too many failed attempts. Try again in 60 seconds.'), { status: 429 })
    api.mockRejectedValue(locked)
    renderPage(<LoginPage />)
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'wrong@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'bad' } })
    const submit = screen.getAllByRole('button', { name: 'Sign In' })
    fireEvent.click(submit[submit.length - 1])
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Too many failed attempts. Try again in 60 seconds.'))
    expect(api).toHaveBeenCalledTimes(1)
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
  it('uses the server demo login in DEMO mode and routes a citizen to the helpdesk', async () => {
    demoLoginEnabled.mockResolvedValue(true)
    demoLogin.mockResolvedValue({ access_token: 't', role: 'Citizen', email: 'victim.demo@citizen.in', name: 'Citizen' })
    renderPage(<LoginPage />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Toggle between LIVE and DEMO mode' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Demo: Citizen (Victim)' }))
    await waitFor(() => expect(demoLogin).toHaveBeenCalledWith('victim.demo@citizen.in'))
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/citizen/helpdesk'))
  })

  // The officer demo uses a mock account, never the seeded admin account.
  it('routes the demo officer to the officer dashboard', async () => {
    demoLoginEnabled.mockResolvedValue(true)
    demoLogin.mockResolvedValue({ access_token: 't', role: 'Demo Officer', email: 'demo.officer@demo.qnetra.in', name: 'Demo Officer' })
    renderPage(<LoginPage />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Toggle between LIVE and DEMO mode' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Demo: Officer' }))
    await waitFor(() => expect(demoLogin).toHaveBeenCalledWith('demo.officer@demo.qnetra.in'))
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/officer/dashboard'))
  })

  // Real login works in both modes: DEMO mode keeps the normal sign-in form.
  it('keeps the real sign-in form in DEMO mode', async () => {
    demoLoginEnabled.mockResolvedValue(true)
    api.mockResolvedValue({ access_token: 't', role: 'Citizen', email: 'citizen@test.in', name: 'Citizen' })
    renderPage(<LoginPage />)
    fireEvent.click(await screen.findByRole('switch', { name: 'Toggle between LIVE and DEMO mode' }))
    await screen.findByRole('button', { name: 'Demo: Citizen (Victim)' })
    fireEvent.change(screen.getByPlaceholderText('Email'), { target: { value: 'citizen@test.in' } })
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'secret123' } })
    const submit = screen.getAllByRole('button', { name: 'Sign In' })
    fireEvent.click(submit[submit.length - 1])
    await waitFor(() => expect(api).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({ method: 'POST' })))
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/citizen/helpdesk'))
  })
})
