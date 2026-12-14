import { useEffect, useState } from 'react'
import { api, ApiError } from '../api'

type Entry = {
  id: number
  actor_email: string
  action: string
  target_type: string
  target_id: string | null
  details: Record<string, unknown>
  created_at: string
}

export default function AuditPage() {
  const [entries, setEntries] = useState<Entry[]>([])
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api<Entry[] | { entries: Entry[] }>('/api/admin/audit')
      .then((r) => setEntries(Array.isArray(r) ? r : r.entries))
      .catch((e) => setError(e instanceof ApiError ? e.message : 'The audit trail could not be loaded.'))
  }, [])
  return (
    <div className="page">
      <h1>Audit trail</h1>
      <p className="muted">Administrative actions, newest first. Secrets are never recorded.</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <table className="data-table">
        <thead>
          <tr>
            <th>When</th>
            <th>Admin</th>
            <th>Action</th>
            <th>Target</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((e) => (
            <tr key={e.id}>
              <td>{new Date(e.created_at).toLocaleString()}</td>
              <td>{e.actor_email}</td>
              <td>{e.action}</td>
              <td>
                {e.target_type}
                {e.target_id ? `: ${e.target_id}` : ''}
              </td>
              <td>
                <code className="small">{JSON.stringify(e.details)}</code>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
