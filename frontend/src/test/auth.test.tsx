// 8.1 sign-in, forced password change, role-aware navigation.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { err, makeUser, me, mockApi, renderApp } from './helpers'

const chatRoutes = {
  'GET /api/status': { body: { can_chat: true, code: null, message: null, repositories_available: 1 } },
  'GET /api/repositories': { body: [] },
  'GET /api/conversations': { body: { conversations: [] } },
}

describe('sign-in', () => {
  it('shows the error message from the server', async () => {
    mockApi({
      'GET /api/auth/me': me(null),
      'POST /api/auth/login': err(401, 'invalid_credentials', 'Incorrect email or password.'),
    })
    renderApp('/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'ana@example.org')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong password!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.')
  })

  it('redirects unauthenticated visitors to sign-in', async () => {
    mockApi({ 'GET /api/auth/me': me(null) })
    renderApp('/')
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('sends a forced password change to the change-password page, from login and from any route', async () => {
    const forced = makeUser({ must_change_password: true })
    mockApi({
      'GET /api/auth/me': me(null),
      'POST /api/auth/login': { body: { user: forced, csrf_token: 'c' } },
      ...chatRoutes,
    })
    renderApp('/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'ana@example.org')
    await userEvent.type(screen.getByLabelText('Password'), 'first-password-123')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText('You must choose a new password before using the platform.')).toBeInTheDocument()
  })

  it('keeps a user with a pending change out of the app', async () => {
    mockApi({ 'GET /api/auth/me': me(makeUser({ must_change_password: true })), ...chatRoutes })
    renderApp('/admin/users')
    expect(await screen.findByRole('heading', { name: 'Change password' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument()
  })

  it('completes the forced change and enters the app', async () => {
    const calls = mockApi({
      'GET /api/auth/me': me(makeUser({ must_change_password: true })),
      'POST /api/auth/change-password': { body: { user: makeUser(), csrf_token: 'c' } },
      ...chatRoutes,
    })
    renderApp('/')
    await userEvent.type(await screen.findByLabelText('Current password'), 'first-password-123')
    await userEvent.type(screen.getByLabelText(/^New password/), 'a-much-better-password')
    await userEvent.type(screen.getByLabelText('Repeat the new password'), 'a-much-better-password')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    const change = calls.find((c) => c.path === '/api/auth/change-password')!
    expect(change.body).toEqual({ current_password: 'first-password-123', new_password: 'a-much-better-password' })
  })
})

describe('navigation', () => {
  it('hides the admin menu from users', async () => {
    mockApi({ 'GET /api/auth/me': me(makeUser()), ...chatRoutes })
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(nav).toHaveTextContent('Chat')
    expect(nav).not.toHaveTextContent('Users')
    expect(nav).not.toHaveTextContent('License')
  })

  it('shows the admin menu to admins', async () => {
    mockApi({ 'GET /api/auth/me': me(makeUser({ role: 'admin' })), ...chatRoutes })
    renderApp('/')
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    for (const item of ['Users', 'Subscription', 'Knowledge graph', 'Usage', 'Audit']) expect(nav).toHaveTextContent(item)
  })

  it('keeps users out of admin pages', async () => {
    mockApi({ 'GET /api/auth/me': me(makeUser()), ...chatRoutes })
    renderApp('/admin/users')
    expect(await screen.findByRole('heading', { name: 'Ask the knowledge graph' })).toBeInTheDocument()
  })

  it('returns to sign-in when the session ends (401)', async () => {
    mockApi({
      'GET /api/auth/me': me(makeUser()),
      'GET /api/status': err(401, 'not_authenticated', 'Please sign in.'),
      'GET /api/repositories': { body: [] },
      'GET /api/conversations': { body: { conversations: [] } },
    })
    renderApp('/')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument())
  })

  it('sends the CSRF cookie value on state-changing requests', async () => {
    document.cookie = 'kgp_csrf=token-123; path=/'
    const calls = mockApi({ 'GET /api/auth/me': me(makeUser()), 'POST /api/auth/logout': { status: 204 }, ...chatRoutes })
    renderApp('/')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    const fetchMock = globalThis.fetch as unknown as { mock: { calls: [string, RequestInit][] } }
    const logout = fetchMock.mock.calls.find(([p]) => p === '/api/auth/logout')!
    expect((logout[1].headers as Record<string, string>)['X-CSRF-Token']).toBe('token-123')
    expect(calls.some((c) => c.path === '/api/auth/logout')).toBe(true)
  })
})

// app-branding (add-bea-brand-identity, rebrand-skai-knowledge-graph-agent)
describe('branding', () => {
  const SKAI = 'https://skai.etsisi.upm.es/'

  function expectSkaiFooter() {
    const footer = screen.getByRole('contentinfo')
    const link = within(footer).getByRole('link', { name: /SKAI Research Group/ })
    expect(link).toHaveAttribute('href', SKAI)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link.getAttribute('rel')).toContain('noopener')
    expect(within(footer).getByRole('img', { name: 'SKAI Research Group' })).toBeInTheDocument()
    expect(footer).toHaveTextContent('ETSI Sistemas Informáticos · Universidad Politécnica de Madrid')
  }

  it('leads the header with the product logo, not the SKAI group logo, and credits SKAI in the footer', async () => {
    mockApi({ 'GET /api/auth/me': me(makeUser()), ...chatRoutes })
    renderApp('/')
    const home = await screen.findByRole('link', { name: 'SKAI Knowledge Graph Agent, home' })
    expect(home).toHaveAttribute('href', '/')
    const header = home.closest('header')!
    expect(within(header).queryByRole('img', { name: 'SKAI Research Group' })).not.toBeInTheDocument()
    expectSkaiFooter()
    // The empty chat shows the product mark (an inline SVG) rather than any image file.
    await screen.findByRole('heading', { name: 'Ask the knowledge graph' })
    expect(document.querySelector('.empty-state svg.empty-mark')).not.toBeNull()
  })

  it('shows the footer on admin pages too', async () => {
    mockApi({
      'GET /api/auth/me': me(makeUser({ role: 'admin' })),
      ...chatRoutes,
      'GET /api/admin/users': { body: [] },
    })
    renderApp('/admin/users')
    await screen.findByRole('link', { name: 'SKAI Knowledge Graph Agent, home' })
    expectSkaiFooter()
  })

  it('sign-in page: product heading, SKAI credit, no workspace footer', async () => {
    mockApi({ 'GET /api/auth/me': me(null) })
    renderApp('/login')
    expect(await screen.findByRole('heading', { level: 1, name: 'SKAI Knowledge Graph Agent' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'SKAI Research Group' })).toHaveAttribute('href', SKAI)
    expect(screen.queryByRole('contentinfo')).not.toBeInTheDocument()
  })

  it('forced password change: product logo, SKAI credit, no workspace footer', async () => {
    mockApi({ 'GET /api/auth/me': me(makeUser({ must_change_password: true })), ...chatRoutes })
    renderApp('/')
    const heading = await screen.findByRole('heading', { name: 'Change password' })
    expect(heading.closest('form')).toHaveTextContent('SKAI Knowledge Graph Agent')
    expect(screen.getByRole('link', { name: 'SKAI Research Group' })).toHaveAttribute('href', SKAI)
    expect(screen.queryByRole('contentinfo')).not.toBeInTheDocument()
  })

  it('shows no trace of the former BeA name on the sign-in, chat or admin pages', async () => {
    mockApi({ 'GET /api/auth/me': me(null) })
    const signIn = renderApp('/login')
    await screen.findByRole('button', { name: 'Sign in' })
    expect(document.body.textContent).not.toMatch(/\bBeA\b/)
    signIn.unmount()

    mockApi({ 'GET /api/auth/me': me(makeUser({ role: 'admin' })), ...chatRoutes, 'GET /api/admin/users': { body: [] } })
    const chat = renderApp('/')
    await screen.findByRole('heading', { name: 'Ask the knowledge graph' })
    expect(document.body.textContent).not.toMatch(/\bBeA\b/)
    chat.unmount()

    renderApp('/admin/users')
    await screen.findByRole('heading', { name: 'Users' })
    expect(document.body.textContent).not.toMatch(/\bBeA\b/)
    expect(document.body.textContent).toContain('SKAI Knowledge Graph Agent')
  })
})
