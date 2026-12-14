import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  api,
  ApiError,
  type ChatMessage,
  type Conversation,
  type ConversationDetail,
  type Repo,
  type Status,
} from '../api'
import { streamRun } from '../sse'
import { applyRunEvent } from './runReducer'
import { AppMark } from '../brand/AppLogo'
import { RepoPanel, Sidebar } from './Sidebar'
import { Thread } from './Thread'

type PostResult = { run_id: string; user_message: ChatMessage; assistant_message: ChatMessage }

const PANELS_KEY = 'kgp.chat.panels'
type Panels = { chats: boolean; repos: boolean }

function loadPanels(): Panels {
  try {
    const v = JSON.parse(localStorage.getItem(PANELS_KEY) ?? '{}')
    return { chats: v.chats !== false, repos: v.repos !== false }
  } catch {
    return { chats: true, repos: true }
  }
}

function PanelIcon({ side }: { side: 'left' | 'right' }) {
  const x = side === 'left' ? 6 : 14
  return (
    <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
      <rect x="2" y="3" width="16" height="14" rx="2.5" />
      <line x1={x} y1="3" x2={x} y2="17" />
    </svg>
  )
}

export default function ChatPage() {
  const { conversationId } = useParams()
  const navigate = useNavigate()
  const [status, setStatus] = useState<Status | null>(null)
  const [repos, setRepos] = useState<Repo[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [runId, setRunId] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [notice, setNotice] = useState<string | null>(null)
  const [panels, setPanels] = useState<Panels>(loadPanels)
  const closeStream = useRef<(() => void) | null>(null)

  function togglePanel(which: keyof Panels) {
    setPanels((p) => {
      const next = { ...p, [which]: !p[which] }
      try {
        localStorage.setItem(PANELS_KEY, JSON.stringify(next))
      } catch {
        /* storage unavailable: keep the choice for this visit only */
      }
      return next
    })
  }

  const loadConversations = useCallback(() => {
    api<{ conversations: Conversation[] }>('/api/conversations')
      .then((r) => setConversations(r.conversations))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    api<Status>('/api/status').then(setStatus).catch(() => undefined)
    api<Repo[]>('/api/repositories').then(setRepos).catch(() => undefined)
    loadConversations()
  }, [loadConversations])

  const follow = useCallback(
    (run: string, assistantId: string) => {
      closeStream.current?.()
      setRunId(run)
      closeStream.current = streamRun(run, (ev) => {
        setMessages((ms) => ms.map((m) => (m.id === assistantId ? applyRunEvent(m, ev) : m)))
        if (ev.type === 'run_completed' || ev.type === 'run_failed' || ev.type === 'run_stopped') {
          setRunId(null)
          loadConversations()
        }
      })
    },
    [loadConversations],
  )

  // Load the selected conversation; reattach to its run if an answer is still in progress.
  useEffect(() => {
    closeStream.current?.()
    closeStream.current = null
    setRunId(null)
    setNotice(null)
    if (!conversationId) {
      setMessages([])
      return
    }
    let cancelled = false
    api<ConversationDetail>(`/api/conversations/${conversationId}`)
      .then((c) => {
        if (cancelled) return
        const running = c.messages.find((m) => m.role === 'assistant' && m.status === 'running' && m.run_id)
        // The stream replays the run from its first event, so start the running message empty.
        setMessages(c.messages.map((m) => (m === running ? { ...m, content: '', tool_calls: [] } : m)))
        if (running?.run_id && c.active_run_id === running.run_id) follow(running.run_id, running.id)
      })
      .catch((e) => {
        if (!cancelled && e instanceof ApiError && e.status === 404) navigate('/', { replace: true })
      })
    return () => {
      cancelled = true
    }
  }, [conversationId, follow, navigate])

  useEffect(() => () => closeStream.current?.(), [])

  async function newChat(go = true): Promise<string> {
    const c = await api<Conversation>('/api/conversations', { body: {} })
    setConversations((cs) => [c, ...cs])
    if (go) navigate(`/c/${c.id}`)
    return c.id
  }

  async function send(e?: FormEvent) {
    e?.preventDefault()
    const text = input.trim()
    if (!text || runId) return
    setNotice(null)
    try {
      const convId = conversationId ?? (await newChat(false))
      const r = await api<PostResult>(`/api/conversations/${convId}/messages`, { body: { content: text } })
      setInput('')
      loadConversations()
      if (!conversationId) {
        navigate(`/c/${convId}`) // loading the conversation reattaches to the run
        return
      }
      setMessages((ms) => [...ms, r.user_message, r.assistant_message])
      follow(r.run_id, r.assistant_message.id)
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : 'The message could not be sent.')
      if (err instanceof ApiError && ['assistant_not_configured', 'assistant_unavailable', 'no_knowledge_graph'].includes(err.code))
        api<Status>('/api/status').then(setStatus).catch(() => undefined)
    }
  }

  async function stop() {
    if (!runId) return
    try {
      await api(`/api/runs/${runId}/stop`, { method: 'POST' })
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : 'The answer could not be stopped.')
    }
  }

  async function rename(id: string, title: string) {
    const c = await api<Conversation>(`/api/conversations/${id}`, { method: 'PATCH', body: { title } })
    setConversations((cs) => cs.map((x) => (x.id === id ? { ...x, title: c.title } : x)))
  }

  async function remove(id: string) {
    await api(`/api/conversations/${id}`, { method: 'DELETE' })
    setConversations((cs) => cs.filter((x) => x.id !== id))
    if (id === conversationId) navigate('/', { replace: true })
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void send()
    }
  }

  const blocked = status !== null && !status.can_chat
  return (
    <div className={`chat${panels.chats ? '' : ' no-chats'}${panels.repos ? '' : ' no-repos'}`}>
      {panels.chats && (
        <Sidebar
          conversations={conversations}
          selectedId={conversationId ?? null}
          onSelect={(id) => navigate(`/c/${id}`)}
          onNew={() => void newChat()}
          onRename={(id, t) => void rename(id, t)}
          onDelete={(id) => void remove(id)}
        />
      )}
      <section className="chat-main">
        <div className="chat-toolbar">
          <button
            type="button"
            className="icon-toggle"
            aria-pressed={panels.chats}
            aria-label={panels.chats ? 'Hide chat list' : 'Show chat list'}
            title={panels.chats ? 'Hide chat list' : 'Show chat list'}
            onClick={() => togglePanel('chats')}
          >
            <PanelIcon side="left" />
          </button>
          <button
            type="button"
            className="icon-toggle"
            aria-pressed={panels.repos}
            aria-label={panels.repos ? 'Hide knowledge graphs' : 'Show knowledge graphs'}
            title={panels.repos ? 'Hide knowledge graphs' : 'Show knowledge graphs'}
            onClick={() => togglePanel('repos')}
          >
            <PanelIcon side="right" />
          </button>
        </div>
        {blocked ? (
          <div className="empty-state" role="status" data-testid={`empty-${status.code}`}>
            <h2>{status.code === 'no_knowledge_graph' ? 'No knowledge graph available' : 'The assistant is not available'}</h2>
            <p>{status.message}</p>
          </div>
        ) : messages.length === 0 ? (
          <div className="empty-state">
            <AppMark size={72} className="empty-mark" />
            <h2>Ask the knowledge graph</h2>
            <p className="muted">
              Questions are answered by an assistant that queries the knowledge graph for you. Each query it runs
              appears in the conversation, labelled with the knowledge graph it used.
            </p>
          </div>
        ) : (
          <Thread messages={messages} />
        )}
        {notice && (
          <p className="error notice-bar" role="alert">
            {notice}
          </p>
        )}
        <form className="composer" onSubmit={send}>
          <textarea
            aria-label="Message"
            placeholder={blocked ? 'Chat is unavailable' : 'Ask a question about the knowledge graph…'}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={blocked || !!runId}
            rows={3}
          />
          {runId ? (
            <button type="button" className="danger" onClick={() => void stop()}>
              Stop
            </button>
          ) : (
            <button type="submit" className="primary" disabled={blocked || !input.trim()}>
              Send
            </button>
          )}
        </form>
        <p className="muted small disclaimer">Answers come from the knowledge graph agent and can contain mistakes.</p>
      </section>
      {panels.repos && <RepoPanel repos={repos} />}
    </div>
  )
}
