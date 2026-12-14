import { AppLogo, SkaiCredit } from '../brand/AppLogo'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError, type Session } from '../api'
import { useAuth } from '../auth'

export default function ChangePasswordPage() {
  const { user, setUser, logout } = useAuth()
  const navigate = useNavigate()
  const forced = !!user?.must_change_password
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (next !== confirm) {
      setError('The new passwords do not match.')
      return
    }
    try {
      const s = await api<Session>('/api/auth/change-password', {
        body: { current_password: current, new_password: next },
      })
      setUser(s.user)
      setDone(true)
      if (forced) navigate('/', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The password could not be changed.')
    }
  }

  return (
    <div className="auth-page">
      <form className="card auth-card" onSubmit={submit}>
        <div className="auth-brand">
          <AppLogo layout="stacked" />
        </div>
        <h1>Change password</h1>
        {forced && (
          <p className="notice" role="status">
            You must choose a new password before using the platform.
          </p>
        )}
        <label>
          Current password
          <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
        </label>
        <label>
          New password (at least 12 characters)
          <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={12} />
        </label>
        <label>
          Repeat the new password
          <input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {done && !forced && <p role="status">Password changed. Your other sessions were signed out.</p>}
        <div className="row">
          <button type="submit" className="primary">
            Change password
          </button>
          {forced ? (
            <button type="button" className="link" onClick={() => void logout()}>
              Sign out
            </button>
          ) : (
            <button type="button" className="link" onClick={() => navigate(-1)}>
              Back
            </button>
          )}
        </div>
      </form>
      <SkaiCredit />
    </div>
  )
}
