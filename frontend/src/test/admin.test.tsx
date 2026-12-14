// 8.4 users and audit; 8.5 license and banner; 8.6 knowledge graph, usage and quotas.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { Endpoint } from '../admin/KnowledgeGraph'
import type { License } from '../admin/License'
import { err, makeUser, me, mockApi, renderApp, type Call } from './helpers'

const ADMIN = makeUser({ id: 'admin-1', email: 'root@example.org', role: 'admin', display_name: 'Root' })
const OTHER_ADMIN = makeUser({ id: 'admin-2', email: 'ops@example.org', role: 'admin', display_name: 'Ops' })
const USER = makeUser({ id: 'u-1', email: 'ana@example.org' })
const STATUS_OK = {
  body: {
    can_chat: true, code: null, message: null, repositories_available: 2,
    admin: { license_status: 'connected', license_reason: null, kg_status: 'ok', kg_reason: null },
  },
}

function adminApi(routes: Parameters<typeof mockApi>[0]) {
  return mockApi({ 'GET /api/auth/me': me(ADMIN), 'GET /api/status': STATUS_OK, ...routes })
}

// ---------- 8.4 ----------

describe('users page', () => {
  it('only enables delete once the exact email is typed', async () => {
    const calls = adminApi({
      'GET /api/admin/users': { body: [ADMIN, USER] },
      'DELETE /api/admin/users/u-1': { status: 204 },
    })
    renderApp('/admin/users')
    const row = (await screen.findByText('ana@example.org')).closest('tr')!
    await userEvent.click(within(row).getByRole('button', { name: 'Delete' }))
    const dialog = screen.getByRole('dialog', { name: 'Delete ana@example.org' })
    const confirm = within(dialog).getByRole('button', { name: 'Delete account' })
    expect(confirm).toBeDisabled()
    await userEvent.type(within(dialog).getByLabelText(/to confirm/), 'ana@example.or')
    expect(confirm).toBeDisabled()
    await userEvent.type(within(dialog).getByLabelText(/to confirm/), 'g')
    expect(confirm).toBeEnabled()
    await userEvent.click(confirm)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(calls.find((c) => c.method === 'DELETE')!.body).toEqual({ confirm: 'ana@example.org' })
  })

  it('cannot delete or deactivate its own account', async () => {
    adminApi({ 'GET /api/admin/users': { body: [ADMIN, USER] } })
    renderApp('/admin/users')
    const row = (await screen.findByText('root@example.org')).closest('tr')!
    expect(within(row).getByRole('button', { name: 'Delete' })).toBeDisabled()
    expect(within(row).getByRole('button', { name: 'Deactivate' })).toBeDisabled()
  })

  it('displays the last-admin error', async () => {
    adminApi({
      'GET /api/admin/users': { body: [ADMIN, OTHER_ADMIN] },
      'PATCH /api/admin/users/admin-2': err(409, 'last_admin', 'This would leave the platform without an active administrator.'),
    })
    renderApp('/admin/users')
    const row = (await screen.findByText('ops@example.org')).closest('tr')!
    await userEvent.click(within(row).getByRole('button', { name: 'Edit' }))
    const dialog = screen.getByRole('dialog', { name: 'Edit ops@example.org' })
    await userEvent.selectOptions(within(dialog).getByLabelText('Role'), 'user')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This would leave the platform without an active administrator.')
  })

  it('creates a user', async () => {
    const calls = adminApi({
      'GET /api/admin/users': { body: [ADMIN] },
      'POST /api/admin/users': { status: 201, body: USER },
    })
    renderApp('/admin/users')
    const form = await screen.findByRole('form', { name: 'Create user' })
    expect(within(form).getByTestId('personal-use-notice')).toHaveTextContent('every account must be yours')
    await userEvent.type(within(form).getByLabelText('Email'), 'ana@example.org')
    await userEvent.type(within(form).getByLabelText('Name'), 'Ana')
    await userEvent.type(within(form).getByLabelText('Initial password'), 'first-password-123')
    await userEvent.click(within(form).getByRole('button', { name: 'Create' }))
    expect(await screen.findByText('User created.')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/admin/users')!.body).toEqual({
      email: 'ana@example.org', display_name: 'Ana', role: 'user', password: 'first-password-123',
    })
  })

  it('shows the audit trail', async () => {
    adminApi({
      'GET /api/admin/audit': {
        body: [{ id: 1, actor_email: 'root@example.org', action: 'user.create', target_type: 'user', target_id: 'ana@example.org', details: { role: 'user' }, created_at: '2026-12-01T09:00:00Z' }],
      },
    })
    renderApp('/admin/audit')
    expect(await screen.findByText('user.create')).toBeInTheDocument()
    expect(screen.getByText('user: ana@example.org')).toBeInTheDocument()
  })
})

// ---------- 8.5 ----------

const KEY = 'sk-ant-oat01-' + 'Z'.repeat(80) + 'ABCD'
const lic = (over: Partial<License>): { body: License } => ({
  body: {
    status: 'not_connected', status_reason: null, masked_token: null, connected_by: null, connected_at: null,
    setup_command: 'claude setup-token', ...over,
  },
})

describe('subscription page', () => {
  it('explains `claude setup-token` and the personal-use condition when not connected', async () => {
    adminApi({ 'GET /api/admin/license': lic({}) })
    const { container } = renderApp('/admin/license')
    expect(await screen.findByText('Not connected')).toBeInTheDocument()
    expect(screen.getByTestId('setup-command')).toHaveTextContent('claude setup-token')
    expect(screen.getByTestId('personal-use-notice')).toHaveTextContent('Personal use only')
    expect(screen.getByLabelText('Subscription token')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Claude Console/ })).toBeNull()
    expect(container.innerHTML).not.toContain('platform.claude.com')
  })

  it('validates, saves and never renders the full token afterwards', async () => {
    const calls = adminApi({
      'GET /api/admin/license': lic({}),
      'PUT /api/admin/license': lic({ status: 'connected', masked_token: '…ABCD', connected_by: 'root@example.org', connected_at: '2026-12-01T09:00:00Z' }),
    })
    const { container } = renderApp('/admin/license')
    await userEvent.type(await screen.findByLabelText('Subscription token'), KEY)
    await userEvent.click(screen.getByRole('button', { name: 'Validate and save' }))
    expect(await screen.findByText('Connected')).toBeInTheDocument()
    expect(screen.getByTestId('masked-token')).toHaveTextContent('…ABCD')
    expect(container.innerHTML).not.toContain(KEY)
    expect(container.innerHTML).not.toContain('Z'.repeat(20))
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ token: KEY })
  })

  it('shows a rejected Console key and clears the input', async () => {
    const consoleKey = 'sk-ant-api03-' + 'Q'.repeat(80)
    adminApi({
      'GET /api/admin/license': lic({}),
      'PUT /api/admin/license': err(400, 'console_key_not_accepted', 'This is a Claude Console API key. Paste the subscription token from `claude setup-token` instead.'),
    })
    const { container } = renderApp('/admin/license')
    await userEvent.type(await screen.findByLabelText('Subscription token'), consoleKey)
    await userEvent.click(screen.getByRole('button', { name: 'Validate and save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Paste the subscription token')
    expect(screen.getByLabelText('Subscription token')).toHaveValue('')
    expect(container.innerHTML).not.toContain(consoleKey)
  })

  it('shows the needs-attention reason with the renew command, and offers replace and remove', async () => {
    adminApi({ 'GET /api/admin/license': lic({ status: 'needs_attention', status_reason: 'The Claude subscription token was rejected (expired or revoked).', masked_token: '…ABCD' }) })
    renderApp('/admin/license')
    const status = await screen.findByTestId('license-status')
    expect(status).toHaveTextContent('Needs attention')
    const alert = within(status).getByRole('alert')
    expect(alert).toHaveTextContent('expired or revoked')
    expect(alert).toHaveTextContent('claude setup-token')
    expect(within(status).getByRole('button', { name: 'Replace token' })).toBeInTheDocument()
    expect(within(status).getByRole('button', { name: 'Remove' })).toBeInTheDocument()
  })

  it('shows the global banner to admins when the token needs attention', async () => {
    mockApi({
      'GET /api/auth/me': me(ADMIN),
      'GET /api/status': { body: { ...STATUS_OK.body, admin: { ...STATUS_OK.body.admin, license_status: 'needs_attention', license_reason: 'Token rejected.' } } },
      'GET /api/repositories': { body: [] },
      'GET /api/conversations': { body: { conversations: [] } },
    })
    renderApp('/')
    const banner = await screen.findByText(/The Claude subscription token needs attention/)
    expect(banner).toHaveTextContent('Token rejected.')
    expect(within(banner).getByRole('link', { name: 'Open subscription settings' })).toHaveAttribute('href', '/admin/license')
  })
})

// ---------- 8.6 ----------

const endpoint = (over: Partial<Endpoint> = {}): { body: Endpoint } => ({
  body: {
    configured: true, base_url: 'http://graphdb:7200', username: 'reader', password_set: true, status: 'ok',
    status_reason: null, last_test_at: null,
    repositories: [
      { id: 'people', display_name: 'people', description: '', excluded: false, present: true, available: true },
      { id: 'projects', display_name: 'projects', description: '', excluded: false, present: true, available: true },
    ],
    ...over,
  },
})

describe('knowledge graph page', () => {
  it('shows the write-access refusal with the writable repositories', async () => {
    adminApi({
      'GET /api/admin/kg-endpoint': endpoint({ configured: false, base_url: null, username: null, password_set: false, status: 'not_configured', repositories: [] }),
      'PUT /api/admin/kg-endpoint': err(400, 'write_access_refused', 'This account can write to the knowledge graph. Use a read-only account.', { writable_repositories: ['people', 'projects'] }),
    })
    renderApp('/admin/knowledge-graph')
    await userEvent.type(await screen.findByLabelText('Base URL'), 'http://graphdb:7200')
    await userEvent.type(screen.getByLabelText('Username'), 'writer')
    await userEvent.type(screen.getByLabelText('Password'), 'writer-dev-password')
    await userEvent.click(screen.getByRole('button', { name: 'Test and save' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Use a read-only account')
    expect(screen.getByTestId('writable-repos')).toHaveTextContent('people, projects')
  })

  it('lets the admin explicitly accept a write-capable account', async () => {
    const accepted = endpoint({
      username: 'writer', status_reason: 'Write access was accepted by root@example.org.',
      write_access: { accepted_by: 'root@example.org', accepted_at: '2026-12-11T10:00:00Z', repositories: ['people', 'projects'] },
    })
    const calls = adminApi({
      'GET /api/admin/kg-endpoint': endpoint({ configured: false, base_url: null, username: null, password_set: false, status: 'not_configured', repositories: [] }),
      'PUT /api/admin/kg-endpoint': (c: Call) =>
        c.body && (c.body as Record<string, unknown>).accept_write_access
          ? accepted
          : err(400, 'write_access_refused', 'This account can write to the knowledge graph (people, projects).', {
              writable_repositories: ['people', 'projects'], can_accept: true,
            }),
      'GET /api/admin/write-attempts': { body: [] },
    })
    renderApp('/admin/knowledge-graph')
    await userEvent.type(await screen.findByLabelText('Base URL'), 'http://graphdb:7200')
    await userEvent.type(screen.getByLabelText('Username'), 'writer')
    await userEvent.type(screen.getByLabelText('Password'), 'writer-dev-password')
    await userEvent.click(screen.getByRole('button', { name: 'Test and save' }))
    const panel = await screen.findByTestId('accept-write-access')
    const accept = within(panel).getByRole('button', { name: 'Accept and save' })
    expect(accept).toBeDisabled()
    await userEvent.click(within(panel).getByRole('checkbox'))
    await userEvent.click(accept)
    expect(await screen.findByText(/write access accepted/)).toBeInTheDocument()
    const warning = screen.getByTestId('write-access-warning')
    expect(warning).toHaveTextContent('This account can write to people, projects')
    expect(warning).toHaveTextContent('accepted by root@example.org')
    const puts = calls.filter((c) => c.method === 'PUT')
    expect(puts[0].body).toEqual({ base_url: 'http://graphdb:7200', username: 'writer', password: 'writer-dev-password' })
    expect(puts[1].body).toEqual({ base_url: 'http://graphdb:7200', username: 'writer', password: 'writer-dev-password', accept_write_access: true })
    expect(screen.queryByTestId('accept-write-access')).toBeNull()
  })

  it('lists refused write attempts', async () => {
    adminApi({
      'GET /api/admin/kg-endpoint': endpoint(),
      'GET /api/admin/write-attempts': {
        body: [{ id: 1, user_email: 'ana@example.org', conversation_id: 'c1', tool: 'sparql_query', repository: 'projects',
                 query: 'DELETE WHERE { ?s ?p ?o }', created_at: '2026-12-11T10:00:00Z' }],
      },
    })
    renderApp('/admin/knowledge-graph')
    const section = await screen.findByRole('region', { name: 'Write attempts' })
    expect(await within(section).findByText('DELETE WHERE { ?s ?p ?o }')).toBeInTheDocument()
    expect(within(section).getByText('ana@example.org')).toBeInTheDocument()
  })

  it('shows a non-blocking banner while write access is accepted', async () => {
    mockApi({
      'GET /api/auth/me': me(ADMIN),
      'GET /api/status': { body: { ...STATUS_OK.body, admin: { ...STATUS_OK.body.admin, kg_write_accepted: true, kg_writable_repositories: ['orca-graph'] } } },
      'GET /api/repositories': { body: [] },
      'GET /api/conversations': { body: { conversations: [] } },
    })
    renderApp('/')
    const banner = await screen.findByTestId('write-accepted-banner')
    expect(banner).toHaveTextContent('can write (orca-graph)')
    expect(within(banner).getByRole('link', { name: 'Review' })).toHaveAttribute('href', '/admin/knowledge-graph')
  })

  it('keeps the stored password when the field is left empty', async () => {
    const calls = adminApi({ 'GET /api/admin/kg-endpoint': endpoint(), 'PUT /api/admin/kg-endpoint': endpoint() })
    renderApp('/admin/knowledge-graph')
    expect(await screen.findByPlaceholderText('Leave empty to keep the stored password')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Test and save' }))
    await screen.findByText(/The account is read-only/)
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({ base_url: 'http://graphdb:7200', username: 'reader' })
  })

  it('shows the unsafe-endpoint banner', async () => {
    adminApi({ 'GET /api/admin/kg-endpoint': endpoint({ status: 'unsafe', status_reason: 'The account can now write to people.' }) })
    renderApp('/admin/knowledge-graph')
    const banner = await screen.findByTestId('unsafe-banner')
    expect(banner).toHaveTextContent('Every query is blocked')
    expect(banner).toHaveTextContent('The account can now write to people.')
  })

  it('toggles repository access and saves names and descriptions', async () => {
    const stored = { id: 'people', display_name: 'people', description: '', present: true, excluded: false, available: true }
    const calls = adminApi({
      'GET /api/admin/kg-endpoint': endpoint(),
      'PATCH /api/admin/kg-repositories/people': (c: Call) => {
        Object.assign(stored, c.body)
        return { body: { ...stored, available: !stored.excluded } }
      },
    })
    renderApp('/admin/knowledge-graph')
    const toggle = await screen.findByLabelText('Available to the assistant: people')
    expect(toggle).toBeChecked()
    await userEvent.click(toggle)
    await waitFor(() => expect(screen.getByLabelText('Available to the assistant: people')).not.toBeChecked())
    expect(calls.filter((c) => c.method === 'PATCH')[0].body).toEqual({ excluded: true })
    const row = screen.getByTestId('repo-people')
    await userEvent.clear(within(row).getByLabelText('Display name of people'))
    await userEvent.type(within(row).getByLabelText('Display name of people'), 'People')
    await userEvent.type(within(row).getByLabelText('Description of people'), 'Staff')
    await userEvent.click(within(row).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(calls.filter((c) => c.method === 'PATCH')).toHaveLength(2))
    expect(calls.filter((c) => c.method === 'PATCH')[1].body).toEqual({ display_name: 'People', description: 'Staff' })
  })
})

describe('usage and quotas', () => {
  const usage = {
    body: {
      default_daily_token_quota: 100000,
      users: [{ user_id: 'u-1', email: 'ana@example.org', display_name: 'Ana', deleted: false, runs: 3, total_tokens: 4500, cost_usd: 0, estimated_cost_usd: 0.12 }],
    },
  }

  it('edits the default quota and rejects invalid input', async () => {
    const calls = adminApi({ 'GET /api/admin/usage': usage, 'PUT /api/admin/quotas/default': { body: { default_daily_token_quota: 50000 } } })
    renderApp('/admin/usage')
    const input = await screen.findByLabelText('Default daily token quota')
    await waitFor(() => expect(input).toHaveValue('100000'))
    expect(screen.getByText('4,500')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Estimated cost (USD)' })).toBeInTheDocument()
    expect(screen.getByText('0.12')).toBeInTheDocument()
    await userEvent.clear(input)
    await userEvent.type(input, 'lots')
    await userEvent.click(screen.getByRole('button', { name: 'Save default' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('whole number')
    await userEvent.clear(input)
    await userEvent.type(input, '50000')
    await userEvent.click(screen.getByRole('button', { name: 'Save default' }))
    expect(await screen.findByText('Default quota saved.')).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/api/admin/quotas/default')!.body).toEqual({ daily_token_quota: 50000 })
  })

  it('sets a custom per-user quota', async () => {
    const calls = adminApi({
      'GET /api/admin/usage': usage,
      'GET /api/admin/usage?user=u-1': { body: { ...usage.body, quota: { mode: 'default', daily_token_quota: 100000, used_today: 1200, resets_at: '2026-12-02T00:00:00Z' } } },
      'PUT /api/admin/users/u-1/quota': { body: { mode: 'custom', daily_token_quota: 2000 } },
    })
    renderApp('/admin/usage')
    await userEvent.click(await screen.findByRole('button', { name: 'Quota' }))
    const editor = await screen.findByRole('group', { name: 'Quota for ana@example.org' })
    expect(await within(editor).findByText(/Used today: 1,200 tokens/)).toBeInTheDocument()
    await userEvent.click(within(editor).getByLabelText('Custom'))
    await userEvent.type(within(editor).getByLabelText('Custom daily token quota'), '2000')
    await userEvent.click(within(editor).getByRole('button', { name: 'Save quota' }))
    expect(await screen.findByText('Quota saved for ana@example.org.')).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/api/admin/users/u-1/quota')!.body).toEqual({ mode: 'custom', daily_token_quota: 2000 })
  })

  it('shows a user their own usage and quota', async () => {
    mockApi({
      'GET /api/auth/me': me(USER),
      'GET /api/me/usage': {
        body: {
          totals: { runs: 3, total_tokens: 4500, cost_usd: 0, estimated_cost_usd: 0.12 },
          days: [{ date: '2026-12-01', runs: 3, total_tokens: 4500 }],
          quota: { daily_token_quota: 10000, used_today: 4500, resets_at: '2026-12-02T00:00:00Z' },
        },
      },
    })
    renderApp('/usage')
    expect(await screen.findByText(/4,500 tokens used of 10,000/)).toBeInTheDocument()
    expect(screen.getByRole('meter', { name: 'Daily quota used' })).toHaveAttribute('aria-valuenow', '45')
    expect(screen.getByTestId('estimated-cost')).toHaveTextContent('$0.12')
  })
})
