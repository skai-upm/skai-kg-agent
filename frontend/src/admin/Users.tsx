import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, ApiError, type User } from '../api'
import { useAuth } from '../auth'

function errText(e: unknown) {
  return e instanceof ApiError ? e.message : 'The action failed.'
}

export function DeleteUserDialog({
  user,
  onCancel,
  onDeleted,
}: {
  readonly user: User
  readonly onCancel: () => void
  readonly onDeleted: () => void
}) {
  const [typed, setTyped] = useState('')
  const [error, setError] = useState<string | null>(null)
  const matches = typed.trim().toLowerCase() === user.email.toLowerCase()
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!matches) return
    try {
      await api(`/api/admin/users/${user.id}`, { method: 'DELETE', body: { confirm: typed.trim() } })
      onDeleted()
    } catch (err) {
      setError(errText(err))
    }
  }
  return (
    <div className="dialog" role="dialog" aria-modal="true" aria-label={`Delete ${user.email}`}>
      <form className="card" onSubmit={submit}>
        <h2>Delete {user.email}?</h2>
        <p>
          This permanently deletes the account, its conversations and its agent session data. Usage records are kept
          for accounting. This cannot be undone.
        </p>
        <label>
          Type <strong>{user.email}</strong> to confirm
          <input value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="row">
          <button type="submit" className="danger" disabled={!matches}>
            Delete account
          </button>
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  )
}

function CreateUserForm({ onCreated }: { readonly onCreated: () => void }) {
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState<'user' | 'admin'>('user')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api('/api/admin/users', { body: { email, display_name: name, role, password } })
      setEmail('')
      setName('')
      setPassword('')
      setRole('user')
      onCreated()
    } catch (err) {
      setError(errText(err))
    }
  }
  return (
    <form className="card inline-form" onSubmit={submit} aria-label="Create user">
      <h2>Create user</h2>
      <label>
        Email <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      </label>
      <label>
        Name <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Role
        <select value={role} onChange={(e) => setRole(e.target.value as 'user' | 'admin')}>
          <option value="user">User</option>
          <option value="admin">Admin</option>
        </select>
      </label>
      <label>
        Initial password <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={12} />
      </label>
      <button type="submit" className="primary">
        Create
      </button>
      <p className="muted small">The user must choose a new password at first sign-in.</p>
      <p className="notice small" role="note" data-testid="personal-use-notice">
        Personal use only: the assistant runs on your own Claude subscription, so every account must be yours.
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}

export default function UsersPage() {
  const { user: me } = useAuth()
  const [users, setUsers] = useState<User[]>([])
  const [q, setQ] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<User | null>(null)
  const [editing, setEditing] = useState<User | null>(null)

  const load = useCallback(() => {
    api<User[]>(`/api/admin/users${q ? `?q=${encodeURIComponent(q)}` : ''}`)
      .then(setUsers)
      .catch((e) => setError(errText(e)))
  }, [q])
  useEffect(load, [load])

  async function act(fn: () => Promise<unknown>, ok: string) {
    setError(null)
    setInfo(null)
    try {
      await fn()
      setInfo(ok)
      load()
    } catch (err) {
      setError(errText(err))
    }
  }

  return (
    <div className="page">
      <h1>Users</h1>
      <CreateUserForm onCreated={() => { setInfo('User created.'); load() }} />
      <div className="row">
        <input aria-label="Search users" placeholder="Search by email or name" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {info && <p role="status">{info}</p>}
      <table className="data-table">
        <thead>
          <tr>
            <th>Email</th>
            <th>Name</th>
            <th>Role</th>
            <th>Status</th>
            <th>Last sign-in</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {users.map((u) => {
            const self = u.id === me?.id
            return (
              <tr key={u.id}>
                <td>{u.email}</td>
                <td>{u.display_name}</td>
                <td>{u.role}</td>
                <td>{u.is_active ? (u.must_change_password ? 'active (password change pending)' : 'active') : 'deactivated'}</td>
                <td>{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : '—'}</td>
                <td className="actions">
                  <button onClick={() => setEditing(u)}>Edit</button>
                  <button
                    onClick={() => {
                      const pw = window.prompt(`New password for ${u.email} (at least 12 characters)`)
                      if (pw) void act(() => api(`/api/admin/users/${u.id}/reset-password`, { body: { password: pw } }), 'Password reset. The user was signed out.')
                    }}
                  >
                    Reset password
                  </button>
                  {u.is_active ? (
                    <button disabled={self} onClick={() => void act(() => api(`/api/admin/users/${u.id}/deactivate`, { method: 'POST' }), 'User deactivated.')}>
                      Deactivate
                    </button>
                  ) : (
                    <button onClick={() => void act(() => api(`/api/admin/users/${u.id}/reactivate`, { method: 'POST' }), 'User reactivated.')}>
                      Reactivate
                    </button>
                  )}
                  <button className="danger" disabled={self} onClick={() => setDeleting(u)}>
                    Delete
                  </button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {editing && (
        <EditUserDialog
          user={editing}
          onClose={() => setEditing(null)}
          onSave={(body) => {
            const target = editing
            setEditing(null)
            void act(() => api(`/api/admin/users/${target.id}`, { method: 'PATCH', body }), 'User updated.')
          }}
        />
      )}
      {deleting && (
        <DeleteUserDialog
          user={deleting}
          onCancel={() => setDeleting(null)}
          onDeleted={() => {
            setDeleting(null)
            setInfo('User deleted.')
            load()
          }}
        />
      )}
    </div>
  )
}

function EditUserDialog({
  user,
  onClose,
  onSave,
}: {
  readonly user: User
  readonly onClose: () => void
  readonly onSave: (body: { email: string; display_name: string; role: string }) => void
}) {
  const [email, setEmail] = useState(user.email)
  const [name, setName] = useState(user.display_name)
  const [role, setRole] = useState<string>(user.role)
  return (
    <div className="dialog" role="dialog" aria-modal="true" aria-label={`Edit ${user.email}`}>
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault()
          onSave({ email, display_name: name, role })
        }}
      >
        <h2>Edit {user.email}</h2>
        <label>
          Email <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Name <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <div className="row">
          <button type="submit" className="primary">
            Save
          </button>
          <button type="button" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  )
}
