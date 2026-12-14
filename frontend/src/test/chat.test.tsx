// 8.2 chat layout and empty states; 8.3 streamed Markdown, tool cards and inline errors.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import type { ChatMessage } from '../api'
import { err, installFakeEventSource, makeUser, me, mockApi, renderApp, type Call } from './helpers'

const READY = { body: { can_chat: true, code: null, message: null, repositories_available: 2 } }
const REPOS = {
  body: [
    { id: 'projects', display_name: 'Research projects', description: 'Projects and funders.' },
    { id: 'people', display_name: 'People', description: 'People and employers.' },
  ],
}
const SPARQL = 'SELECT ?p WHERE { ?p a <https://schema.org/ResearchProject> } LIMIT 10'

function msg(over: Partial<ChatMessage>): ChatMessage {
  return { id: 'm', role: 'assistant', content: '', status: 'complete', error_code: null, error_message: null, run_id: null, created_at: null, tool_calls: [], ...over }
}

function chatApi(extra: Record<string, Parameters<typeof mockApi>[0][string]> = {}) {
  return mockApi({
    'GET /api/auth/me': me(makeUser()),
    'GET /api/status': READY,
    'GET /api/repositories': REPOS,
    'GET /api/conversations': { body: { conversations: [{ id: 'c1', title: 'Projects', created_at: '', updated_at: '', active_run_id: null }] } },
    'GET /api/conversations/c1': { body: { id: 'c1', title: 'Projects', created_at: '', updated_at: '', active_run_id: null, messages: [] } },
    'POST /api/conversations/c1/messages': (c: Call) => ({
      status: 202,
      body: {
        run_id: 'r1',
        user_message: msg({ id: 'u1', role: 'user', content: (c.body as { content: string }).content }),
        assistant_message: msg({ id: 'a1', status: 'running', run_id: 'r1' }),
      },
    }),
    'POST /api/runs/r1/stop': { status: 202, body: { stopping: true } },
    ...extra,
  })
}

async function ask(text = 'How many projects are there?') {
  const box = await screen.findByLabelText('Message')
  await userEvent.type(box, text)
  await userEvent.click(screen.getByRole('button', { name: 'Send' }))
}

let lastES: ReturnType<typeof installFakeEventSource>
beforeEach(() => {
  lastES = installFakeEventSource()
  localStorage.clear()
})

describe('chat layout (8.2)', () => {
  it('lists the available knowledge graphs', async () => {
    chatApi()
    renderApp('/')
    const panel = await screen.findByRole('region', { name: 'Available knowledge graphs' })
    expect(await within(panel).findByText('Research projects')).toBeInTheDocument()
    expect(within(panel).getByText('People and employers.')).toBeInTheDocument()
  })

  it('hides and shows each side panel, and remembers the choice', async () => {
    chatApi()
    const { unmount } = renderApp('/')
    await screen.findByRole('region', { name: 'Available knowledge graphs' })
    expect(screen.getByRole('complementary', { name: 'Conversations' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Hide chat list' }))
    expect(screen.queryByRole('complementary', { name: 'Conversations' })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Available knowledge graphs' })).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Hide knowledge graphs' }))
    expect(screen.queryByRole('region', { name: 'Available knowledge graphs' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show chat list' })).toHaveAttribute('aria-pressed', 'false')

    unmount()
    renderApp('/')
    expect(await screen.findByRole('button', { name: 'Show knowledge graphs' })).toBeInTheDocument()
    expect(screen.queryByRole('complementary', { name: 'Conversations' })).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Show chat list' }))
    await userEvent.click(screen.getByRole('button', { name: 'Show knowledge graphs' }))
    expect(screen.getByRole('complementary', { name: 'Conversations' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Available knowledge graphs' })).toBeInTheDocument()
  })

  it.each([
    ['no_knowledge_graph', 'No knowledge graph is available yet. Contact your administrator.', 'No knowledge graph available'],
    ['assistant_not_configured', 'The assistant is not configured yet. Contact your administrator.', 'The assistant is not available'],
    ['assistant_unavailable', 'The assistant is temporarily unavailable. Please try again later.', 'The assistant is not available'],
  ])('shows the %s empty state and disables the input', async (code, message, heading) => {
    chatApi({ 'GET /api/status': { body: { can_chat: false, code, message, repositories_available: 0 } } })
    renderApp('/')
    const empty = await screen.findByTestId(`empty-${code}`)
    expect(empty).toHaveTextContent(heading)
    expect(empty).toHaveTextContent(message)
    expect(screen.getByLabelText('Message')).toBeDisabled()
  })

  it('sends, disables the input while running, and stops', async () => {
    const calls = chatApi()
    renderApp('/c/c1')
    await ask()
    expect(await screen.findByText('How many projects are there?')).toBeInTheDocument()
    expect(screen.getByLabelText('Message')).toBeDisabled()
    expect(lastES().url).toBe('/api/runs/r1/events')
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/runs/r1/stop')).toBe(true)
    lastES().emit({ type: 'run_stopped', reason: 'user', message: 'Stopped.' }, 2)
    expect(await screen.findByRole('button', { name: 'Send' })).toBeInTheDocument()
    expect(screen.getByLabelText('Message')).not.toBeDisabled()
    expect(lastES().closed).toBe(true)
  })

  it('does not send an empty message', async () => {
    const calls = chatApi()
    renderApp('/c/c1')
    await userEvent.type(await screen.findByLabelText('Message'), '   ')
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
    expect(calls.some((c) => c.path.endsWith('/messages'))).toBe(false)
  })

  it('renames and deletes conversations', async () => {
    const calls = chatApi({
      'PATCH /api/conversations/c1': { body: { id: 'c1', title: 'Funding', created_at: '', updated_at: '', active_run_id: null } },
      'DELETE /api/conversations/c1': { status: 204 },
    })
    window.prompt = () => 'Funding'
    window.confirm = () => true
    renderApp('/c/c1')
    await userEvent.click(await screen.findByRole('button', { name: 'Rename Projects' }))
    expect(await screen.findByText('Funding')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete Funding' }))
    await waitFor(() => expect(screen.queryByText('Funding')).not.toBeInTheDocument())
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ title: 'Funding' })
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/conversations/c1')).toBe(true)
  })
})

describe('streaming (8.3)', () => {
  it('renders text progressively as sanitised Markdown', async () => {
    chatApi()
    renderApp('/c/c1')
    await ask()
    const es = lastES()
    es.emit({ type: 'run_started', run_id: 'r1', message_id: 'a1' }, 1)
    es.emit({ type: 'text_delta', text: 'There are **3' }, 2)
    const answer = await screen.findByTestId('msg-assistant')
    expect(answer).toHaveTextContent('There are **3') // partial text shows before the answer ends
    es.emit({ type: 'text_delta', text: '** projects. <script>alert(1)</script><img src=x onerror=alert(2)>' }, 3)
    es.emit({ type: 'run_completed' }, 4)
    expect(answer.querySelector('strong')).toHaveTextContent('3')
    expect(answer.innerHTML).not.toContain('<script')
    expect(answer.querySelector('img')).toBeNull()
  })

  it('shows a collapsible tool card with repository, highlighted SPARQL and a result table', async () => {
    chatApi()
    renderApp('/c/c1')
    await ask()
    const es = lastES()
    es.replay([
      { type: 'run_started', run_id: 'r1', message_id: 'a1' },
      { type: 'tool_call_started', id: 't1', tool: 'sparql_query', repository: 'projects', input: { repository: 'projects', query: SPARQL } },
    ])
    const card = await screen.findByTestId('tool-card')
    expect(card.tagName).toBe('DETAILS')
    expect(card).not.toHaveAttribute('open')
    expect(within(card).getByText('Queried knowledge graph')).toBeInTheDocument()
    expect(within(card).getByText('projects')).toBeInTheDocument()
    expect(within(card).getByText('running')).toBeInTheDocument()
    es.emit({
      type: 'tool_call_finished', id: 't1', status: 'done', is_error: false,
      preview: { variables: ['p'], rows: [{ p: { type: 'iri', value: 'https://example.org/kg/project/graphrag' } }], row_count: 1, truncated: false },
    }, 3)
    expect(within(card).getByText('done')).toBeInTheDocument()
    const query = within(card).getByLabelText('SPARQL query')
    expect(query).toHaveTextContent(SPARQL)
    expect(query.querySelector('.tok-kw')).toHaveTextContent('SELECT')
    expect(query.querySelector('.tok-var')).toHaveTextContent('?p')
    const table = within(card).getByRole('table')
    expect(within(table).getByRole('columnheader', { name: 'p' })).toBeInTheDocument()
    expect(within(table).getByText('https://example.org/kg/project/graphrag')).toBeInTheDocument()
  })

  it('marks a failed tool call and shows its error', async () => {
    chatApi()
    renderApp('/c/c1')
    await ask()
    lastES().replay([
      { type: 'tool_call_started', id: 't1', tool: 'sparql_query', repository: 'people', input: { query: 'SELECT' } },
      { type: 'tool_call_finished', id: 't1', status: 'failed', is_error: true, preview: 'The knowledge graph is temporarily unavailable.' },
    ])
    const card = await screen.findByTestId('tool-card')
    expect(card).toHaveClass('tool-failed')
    expect(within(card).getByText('failed')).toBeInTheDocument()
    expect(within(card).getByRole('alert')).toHaveTextContent('The knowledge graph is temporarily unavailable.')
  })

  it.each([
    ['assistant_busy', 'The assistant is busy right now. Please try again in a minute.'],
    ['assistant_unavailable', 'The assistant is temporarily unavailable. Please try again later.'],
    ['run_timeout', 'The answer took too long and was stopped. Try a narrower question.'],
  ])('shows a %s run failure inline and keeps the conversation usable', async (code, message) => {
    chatApi()
    renderApp('/c/c1')
    await ask()
    lastES().replay([{ type: 'text_delta', text: 'Partial' }, { type: 'run_failed', code, message }])
    const answer = await screen.findByTestId('msg-assistant')
    expect(within(answer).getByRole('alert')).toHaveTextContent(message)
    expect(answer).toHaveTextContent('Partial')
    expect(screen.getByLabelText('Message')).not.toBeDisabled()
  })

  it('shows the turn-limit notice and keeps the partial answer', async () => {
    chatApi()
    renderApp('/c/c1')
    await ask()
    lastES().replay([
      { type: 'text_delta', text: 'I looked at several things' },
      { type: 'run_stopped', reason: 'turn_limit', message: 'The answer reached the maximum number of steps and was stopped.' },
    ])
    const answer = await screen.findByTestId('msg-assistant')
    expect(answer).toHaveTextContent('I looked at several things')
    expect(within(answer).getByRole('status')).toHaveTextContent('maximum number of steps')
  })

  it.each([
    [err(429, 'quota_exceeded', 'You have used your daily allowance. It resets at 00:00 UTC.')],
    [err(409, 'run_in_progress', 'An answer is still in progress. Wait for it to finish or stop it first.')],
    [err(503, 'platform_busy', 'The assistant is handling too many requests right now. Please try again shortly.')],
  ])('shows a refused submission inline (%#)', async (reply) => {
    chatApi({ 'POST /api/conversations/c1/messages': reply })
    renderApp('/c/c1')
    await ask()
    const message = (reply.body as { detail: { message: string } }).detail.message
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByLabelText('Message')).toHaveValue('How many projects are there?')
  })

  it('reattaches to a running answer when the conversation is opened', async () => {
    chatApi({
      'GET /api/conversations/c1': {
        body: {
          id: 'c1', title: 'Projects', created_at: '', updated_at: '', active_run_id: 'r9',
          messages: [msg({ id: 'u0', role: 'user', content: 'Q' }), msg({ id: 'a0', status: 'running', run_id: 'r9', content: 'Checkpointed' })],
        },
      },
    })
    renderApp('/c/c1')
    await waitFor(() => expect(lastES()?.url).toBe('/api/runs/r9/events'))
    lastES().replay([{ type: 'text_delta', text: 'Checkpointed and more' }, { type: 'run_completed' }])
    const answer = await screen.findByTestId('msg-assistant')
    expect(answer).toHaveTextContent('Checkpointed and more')
    expect(answer.textContent).not.toContain('CheckpointedCheckpointed')
  })
})
