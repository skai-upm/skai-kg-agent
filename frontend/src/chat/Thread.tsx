import { useEffect, useRef } from 'react'
import type { ChatMessage } from '../api'
import { renderMarkdown } from '../markdown'
import { ToolCard } from './ToolCard'

export function MessageView({ msg }: { readonly msg: ChatMessage }) {
  if (msg.role === 'user') {
    return (
      <div className="msg msg-user" data-testid="msg-user">
        <div className="bubble">{msg.content}</div>
      </div>
    )
  }
  const running = msg.status === 'running'
  return (
    <div className="msg msg-assistant" data-testid="msg-assistant" aria-busy={running}>
      {msg.tool_calls.length > 0 && (
        <div className="tool-list">
          {msg.tool_calls.map((t) => (
            <ToolCard key={t.id} call={t} />
          ))}
        </div>
      )}
      {msg.content ? (
        <div className="markdown" dangerouslySetInnerHTML={{ __html: renderMarkdown(msg.content) }} />
      ) : running ? (
        <p className="muted thinking">Working on it…</p>
      ) : null}
      {msg.status === 'stopped' && (
        <p className={msg.error_code === 'turn_limit' ? 'notice' : 'muted small'} role="status">
          {msg.error_message || 'Stopped.'}
        </p>
      )}
      {msg.status === 'failed' && (
        <p className="error" role="alert">
          {msg.error_message || 'Something went wrong while answering. Please try again.'}
        </p>
      )}
    </div>
  )
}

export function Thread({ messages }: { readonly messages: ChatMessage[] }) {
  const end = useRef<HTMLDivElement>(null)
  const last = messages[messages.length - 1]
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'end' })
  }, [messages.length, last?.content.length, last?.tool_calls.length])
  return (
    <div className="thread" aria-live="polite">
      {messages.map((m) => (
        <MessageView key={m.id} msg={m} />
      ))}
      <div ref={end} />
    </div>
  )
}
