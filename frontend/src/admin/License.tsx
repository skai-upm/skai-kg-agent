import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '../api'

export type License = {
  status: 'not_connected' | 'connected' | 'needs_attention'
  status_reason: string | null
  masked_token: string | null
  connected_by: string | null
  connected_at: string | null
  setup_command: string
}

const STATUS_TEXT: Record<License['status'], string> = {
  not_connected: 'Not connected',
  connected: 'Connected',
  needs_attention: 'Needs attention',
}

export default function LicensePage() {
  const [lic, setLic] = useState<License | null>(null)
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)

  useEffect(() => {
    api<License>('/api/admin/license')
      .then(setLic)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'The license status could not be loaded.'))
  }, [])

  async function save(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      const l = await api<License>('/api/admin/license', { method: 'PUT', body: { token: key } })
      setLic(l)
      setEditing(false)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The token could not be saved.')
    } finally {
      setKey('') // the full token is never kept or shown after submitting
      setBusy(false)
    }
  }

  async function remove() {
    if (!window.confirm('Remove the license? No account will be able to chat until a new token is connected.')) return
    try {
      setLic(await api<License>('/api/admin/license', { method: 'DELETE' }))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The license could not be removed.')
    }
  }

  const showForm = lic && (lic.status === 'not_connected' || editing)
  return (
    <div className="page narrow">
      <h1>Claude subscription</h1>
      <div className="card explainer">
        <p>
          The assistant runs on this server with <strong>your own Claude subscription</strong>, the same account you
          sign in with when you use Claude Code locally. Every platform account uses this token.
        </p>
        <ol>
          <li>
            On your computer, run <code data-testid="setup-command">{lic?.setup_command ?? 'claude setup-token'}</code>{' '}
            and sign in with your Claude account.
          </li>
          <li>Copy the token it prints and paste it below. It is checked, encrypted and never shown again.</li>
        </ol>
        <p className="muted">
          Checking the token runs one very short request, which uses a few tokens from your plan. Usage counts against
          your plan's limits, shared with your other Claude use.
        </p>
        <p className="notice" role="note" data-testid="personal-use-notice">
          <strong>Personal use only.</strong> A Claude subscription may be used only by its holder. Every account on
          this platform must be yours. If anyone else will use it, the platform must go back to a Claude Console API
          key (see the deployment guide).
        </p>
      </div>

      {lic && (
        <div className="card" data-testid="license-status">
          <h2>
            Status: <span className={`status status-${lic.status}`}>{STATUS_TEXT[lic.status]}</span>
          </h2>
          {lic.status === 'needs_attention' && (
            <p className="error" role="alert">
              {lic.status_reason ?? 'The last agent run failed with this token.'} No account can chat until a working
              token is connected. Run <code>{lic.setup_command}</code> again and paste the new token.
            </p>
          )}
          {lic.masked_token && (
            <p>
              Token: <code data-testid="masked-token">{lic.masked_token}</code>
              {lic.connected_by && (
                <span className="muted">
                  {' '}
                  · connected by {lic.connected_by}
                  {lic.connected_at ? ` on ${new Date(lic.connected_at).toLocaleString()}` : ''}
                </span>
              )}
            </p>
          )}
          {lic.status !== 'not_connected' && !editing && (
            <div className="row">
              <button onClick={() => setEditing(true)}>Replace token</button>
              <button className="danger" onClick={() => void remove()}>
                Remove
              </button>
            </div>
          )}
        </div>
      )}

      {showForm && (
        <form className="card" onSubmit={save} aria-label="Connect subscription token">
          <label>
            Subscription token
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              placeholder="sk-ant-oat01-…"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              required
            />
          </label>
          <div className="row">
            <button type="submit" className="primary" disabled={busy || !key.trim()}>
              {busy ? 'Validating…' : 'Validate and save'}
            </button>
            {editing && (
              <button type="button" onClick={() => setEditing(false)}>
                Cancel
              </button>
            )}
          </div>
        </form>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
