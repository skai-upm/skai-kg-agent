import type { Conversation, Repo } from '../api'

type Props = {
  readonly conversations: Conversation[]
  readonly selectedId: string | null
  readonly onSelect: (id: string) => void
  readonly onNew: () => void
  readonly onRename: (id: string, title: string) => void
  readonly onDelete: (id: string) => void
}

export function Sidebar({ conversations, selectedId, onSelect, onNew, onRename, onDelete }: Props) {
  return (
    <aside className="sidebar" aria-label="Conversations">
      <button className="primary wide" onClick={onNew}>
        New chat
      </button>
      {conversations.length === 0 && <p className="muted small pad">No conversations yet.</p>}
      <ul className="conv-list">
        {conversations.map((c) => (
          <li key={c.id} className={c.id === selectedId ? 'active' : ''}>
            <button className="conv-title" onClick={() => onSelect(c.id)} title={c.title}>
              {c.title}
              {c.active_run_id && <span className="dot dot-running" aria-label="answering" />}
            </button>
            <span className="conv-actions">
              <button
                className="icon"
                aria-label={`Rename ${c.title}`}
                onClick={() => {
                  const t = window.prompt('Rename conversation', c.title)
                  if (t && t.trim()) onRename(c.id, t.trim())
                }}
              >
                ✎
              </button>
              <button
                className="icon"
                aria-label={`Delete ${c.title}`}
                onClick={() => {
                  if (window.confirm(`Delete “${c.title}”? Its messages cannot be recovered.`)) onDelete(c.id)
                }}
              >
                🗑
              </button>
            </span>
          </li>
        ))}
      </ul>
    </aside>
  )
}

export function RepoPanel({ repos }: { readonly repos: Repo[] }) {
  return (
    <section className="repo-panel" aria-label="Available knowledge graphs">
      <h2>Available knowledge graphs</h2>
      {repos.length === 0 ? (
        <p className="muted small">None available.</p>
      ) : (
        <ul>
          {repos.map((r) => (
            <li key={r.id}>
              <strong>{r.display_name}</strong> <code className="muted small">{r.id}</code>
              {r.description && <p className="muted small">{r.description}</p>}
            </li>
          ))}
        </ul>
      )}
      <p className="muted small">The assistant chooses which of these to query for each question.</p>
    </section>
  )
}
