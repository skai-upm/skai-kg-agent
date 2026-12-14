import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '../api'

export type RepoAdmin = {
  id: string
  display_name: string
  description: string
  excluded: boolean
  present: boolean
  available: boolean
}

export type Endpoint = {
  configured: boolean
  base_url: string | null
  username: string | null
  password_set: boolean
  status: 'not_configured' | 'ok' | 'unsafe' | string
  status_reason: string | null
  last_test_at: string | null
  repositories: RepoAdmin[]
  write_access?: { accepted_by: string | null; accepted_at: string | null; repositories: string[] } | null
}

export type WriteAttempt = {
  id: number
  user_email: string
  conversation_id: string | null
  tool: string
  repository: string | null
  query: string
  created_at: string
}

function WriteAttempts() {
  const [rows, setRows] = useState<WriteAttempt[] | null>(null)
  useEffect(() => {
    api<WriteAttempt[]>('/api/admin/write-attempts').then(setRows).catch(() => setRows([]))
  }, [])
  return (
    <section className="card" aria-label="Write attempts">
      <h2>Write attempts</h2>
      <p className="muted">
        Writes the platform refused during answers, for example after a user asked to change data or text in the
        graph tried to instruct the assistant. Each one stopped its answer; the graph was not changed.
      </p>
      {rows === null && <p className="muted">Loading…</p>}
      {rows?.length === 0 && <p className="muted" data-testid="no-write-attempts">No write attempts.</p>}
      {rows && rows.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>When</th>
              <th>User</th>
              <th>Repository</th>
              <th>Refused query</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.id}>
                <td>{new Date(a.created_at).toLocaleString()}</td>
                <td>{a.user_email}</td>
                <td>{a.repository ?? '—'}</td>
                <td>
                  <code className="small">{a.query}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

function RepoRow({ repo, onChange }: { readonly repo: RepoAdmin; readonly onChange: (r: RepoAdmin) => void }) {
  const [name, setName] = useState(repo.display_name)
  const [desc, setDesc] = useState(repo.description)
  const [error, setError] = useState<string | null>(null)
  const dirty = name !== repo.display_name || desc !== repo.description

  async function patch(body: Partial<RepoAdmin>) {
    setError(null)
    try {
      onChange(await api<RepoAdmin>(`/api/admin/kg-repositories/${encodeURIComponent(repo.id)}`, { method: 'PATCH', body }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The change could not be saved.')
    }
  }

  return (
    <tr data-testid={`repo-${repo.id}`}>
      <td>
        <code>{repo.id}</code>
        {!repo.present && <p className="muted small">Not found on the last sync</p>}
      </td>
      <td>
        <label className="toggle">
          <input
            type="checkbox"
            checked={!repo.excluded}
            onChange={(e) => void patch({ excluded: !e.target.checked })}
            aria-label={`Available to the assistant: ${repo.id}`}
          />
          {repo.excluded ? 'Excluded' : 'Available'}
        </label>
      </td>
      <td>
        <input aria-label={`Display name of ${repo.id}`} value={name} onChange={(e) => setName(e.target.value)} />
      </td>
      <td>
        <textarea
          aria-label={`Description of ${repo.id}`}
          value={desc}
          rows={2}
          onChange={(e) => setDesc(e.target.value)}
          placeholder="What this repository contains. The assistant reads this to decide where to look."
        />
        {error && (
          <p className="error small" role="alert">
            {error}
          </p>
        )}
      </td>
      <td>
        <button disabled={!dirty || !name.trim()} onClick={() => void patch({ display_name: name, description: desc })}>
          Save
        </button>
      </td>
    </tr>
  )
}

export default function KnowledgeGraphPage() {
  const [ep, setEp] = useState<Endpoint | null>(null)
  const [baseUrl, setBaseUrl] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<{ message: string; writable?: string[]; canAccept?: boolean } | null>(null)
  const [understood, setUnderstood] = useState(false)
  const [info, setInfo] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  function adopt(e: Endpoint) {
    setEp(e)
    setBaseUrl(e.base_url ?? '')
    setUsername(e.username ?? '')
  }

  useEffect(() => {
    api<Endpoint>('/api/admin/kg-endpoint').then(adopt).catch(() => setError({ message: 'The settings could not be loaded.' }))
  }, [])

  async function submit(acceptWriteAccess: boolean) {
    setError(null)
    setInfo(null)
    setBusy(true)
    try {
      const body: Record<string, string | boolean> = { base_url: baseUrl, username }
      if (password) body.password = password
      if (acceptWriteAccess) body.accept_write_access = true
      const saved = await api<Endpoint>('/api/admin/kg-endpoint', { method: 'PUT', body })
      adopt(saved)
      setPassword('')
      setUnderstood(false)
      setInfo(
        saved.write_access
          ? 'Connected with write access accepted. The assistant still only runs read queries.'
          : 'Connected. The account is read-only and the repositories were synchronised.',
      )
    } catch (err) {
      if (err instanceof ApiError)
        setError({
          message: err.message,
          writable: err.detail.writable_repositories as string[] | undefined,
          canAccept: err.code === 'write_access_refused' && err.detail.can_accept === true,
        })
      else setError({ message: 'The endpoint could not be saved.' })
    } finally {
      setBusy(false)
    }
  }

  function save(e: FormEvent) {
    e.preventDefault()
    void submit(false)
  }

  async function retest() {
    setError(null)
    setInfo(null)
    setBusy(true)
    try {
      const r = await api<{ outcome: string; message: string; endpoint: Endpoint }>('/api/admin/kg-endpoint/test', { method: 'POST' })
      adopt(r.endpoint)
      if (r.outcome === 'ok') setInfo(r.message || 'The endpoint works and the account is read-only.')
      else setError({ message: r.message })
    } catch (err) {
      setError({ message: err instanceof ApiError ? err.message : 'The test failed.' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <h1>Knowledge graph</h1>
      {ep?.status === 'unsafe' && (
        <div className="banner banner-error" role="alert" data-testid="unsafe-banner">
          The configured GraphDB account can write to the knowledge graph. Every query is blocked until you save
          credentials of a read-only account or explicitly accept write access. {ep.status_reason}
        </div>
      )}
      {!ep && !error && <p className="muted">Loading…</p>}
      {/* Rendered only once loaded, so the stored values never overwrite what the admin types. */}
      {ep && (
      <form className="card" onSubmit={save} aria-label="GraphDB endpoint">
        <h2>GraphDB endpoint</h2>
        <p className="muted">
          Use a GraphDB account that can only read whenever possible. If the account can write (for example because
          GraphDB security is disabled), you can explicitly accept that. The assistant never changes the knowledge
          graph either way: the platform only ever sends read queries.
        </p>
        <label>
          Base URL
          <input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://graphdb.example.org" required />
        </label>
        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            placeholder={ep?.password_set ? 'Leave empty to keep the stored password' : ''}
          />
        </label>
        <div className="row">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? 'Testing…' : 'Test and save'}
          </button>
          {ep?.configured && (
            <button type="button" onClick={() => void retest()} disabled={busy}>
              Test again
            </button>
          )}
        </div>
        {error && (
          <div className="error" role="alert">
            <p>{error.message}</p>
            {error.writable && error.writable.length > 0 && (
              <p data-testid="writable-repos">Writable repositories: {error.writable.join(', ')}</p>
            )}
          </div>
        )}
        {error?.canAccept && (
          <fieldset className="notice" data-testid="accept-write-access">
            <legend>Accept write access</legend>
            <p>
              If you cannot use a read-only account, you can still save this endpoint. The assistant will only ever
              send read queries: updates and any other write request are blocked by the platform before they reach
              GraphDB, and every attempt stops the answer and is listed below. GraphDB itself will not stop a write.
            </p>
            <label className="toggle">
              <input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
              I understand that this account can write and that only the platform keeps the assistant read-only.
            </label>
            <div className="row">
              <button type="button" className="danger" disabled={!understood || busy} onClick={() => void submit(true)}>
                Accept and save
              </button>
            </div>
          </fieldset>
        )}
        {info && <p role="status">{info}</p>}
        {ep?.write_access && (
          <div className="notice" role="note" data-testid="write-access-warning">
            <p>
              <strong>This account can write</strong> to {ep.write_access.repositories.join(', ')}. Write access was
              accepted by {ep.write_access.accepted_by}
              {ep.write_access.accepted_at ? ` on ${new Date(ep.write_access.accepted_at).toLocaleString()}` : ''}.
              Only the platform keeps the assistant read-only.
            </p>
            <p className="small">
              Recommended: enable GraphDB security and create a user with read access only, then save it here. The
              acceptance is cleared automatically once the account is read-only.
            </p>
          </div>
        )}
        {ep && (
          <p className="muted small">
            Status: {ep.status}
            {ep.last_test_at ? ` · last checked ${new Date(ep.last_test_at).toLocaleString()}` : ''}
          </p>
        )}
      </form>
      )}

      {ep && ep.repositories.length > 0 && (
        <section className="card">
          <h2>Repositories</h2>
          <p className="muted">
            Every repository is available to the assistant unless you exclude it; new repositories are available by
            default. Names and descriptions are shown to users and given to the assistant.
          </p>
          <table className="data-table">
            <thead>
              <tr>
                <th>Id</th>
                <th>Assistant access</th>
                <th>Name</th>
                <th>Description</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {ep.repositories.map((r) => (
                <RepoRow
                  key={r.id}
                  repo={r}
                  onChange={(nr) => setEp({ ...ep, repositories: ep.repositories.map((x) => (x.id === nr.id ? nr : x)) })}
                />
              ))}
            </tbody>
          </table>
        </section>
      )}
      {ep?.configured && <WriteAttempts />}
    </div>
  )
}
