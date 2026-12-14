import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import { fmt } from '../format'

type Row = {
  user_id: string | null
  email: string
  display_name: string | null
  deleted: boolean
  runs: number
  total_tokens: number
  cost_usd: number
  estimated_cost_usd: number
}

type Quota = { mode: 'default' | 'custom'; daily_token_quota: number | null; used_today: number; resets_at: string }

type UsageResponse = { users: Row[]; default_daily_token_quota: number | null; quota?: Quota }


function parseQuota(text: string): number | null | undefined {
  const t = text.trim()
  if (t === '') return null // unlimited
  const n = Number(t)
  return Number.isInteger(n) && n >= 1 ? n : undefined
}

function UserQuotaEditor({ row, onSaved }: { readonly row: Row; readonly onSaved: () => void }) {
  const [quota, setQuota] = useState<Quota | null>(null)
  const [mode, setMode] = useState<'default' | 'custom'>('default')
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api<UsageResponse>(`/api/admin/usage?user=${row.user_id}`).then((r) => {
      if (!r.quota) return
      setQuota(r.quota)
      setMode(r.quota.mode)
      setValue(r.quota.mode === 'custom' && r.quota.daily_token_quota !== null ? String(r.quota.daily_token_quota) : '')
    })
  }, [row.user_id])

  async function save() {
    setError(null)
    const q = mode === 'custom' ? parseQuota(value) : null
    if (q === undefined) {
      setError('Enter a whole number of tokens, or leave it empty for unlimited.')
      return
    }
    try {
      await api(`/api/admin/users/${row.user_id}/quota`, { method: 'PUT', body: { mode, daily_token_quota: q } })
      onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The quota could not be saved.')
    }
  }

  return (
    <div className="card" aria-label={`Quota for ${row.email}`} role="group">
      <h3>Daily quota for {row.email}</h3>
      {quota && (
        <p className="muted small">
          Used today: {fmt(quota.used_today)} tokens · resets {new Date(quota.resets_at).toLocaleString()}
        </p>
      )}
      <label>
        <input type="radio" name="mode" checked={mode === 'default'} onChange={() => setMode('default')} /> Platform default
      </label>
      <label>
        <input type="radio" name="mode" checked={mode === 'custom'} onChange={() => setMode('custom')} /> Custom
      </label>
      {mode === 'custom' && (
        <input aria-label="Custom daily token quota" placeholder="Unlimited" value={value} onChange={(e) => setValue(e.target.value)} />
      )}
      <button className="primary" onClick={() => void save()}>
        Save quota
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}

export default function UsageAdminPage() {
  const [data, setData] = useState<UsageResponse | null>(null)
  const [defaultQuota, setDefaultQuota] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [selected, setSelected] = useState<Row | null>(null)

  const load = useCallback(() => {
    api<UsageResponse>('/api/admin/usage')
      .then((r) => {
        setData(r)
        setDefaultQuota(r.default_daily_token_quota === null ? '' : String(r.default_daily_token_quota))
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : 'Usage could not be loaded.'))
  }, [])
  useEffect(load, [load])

  async function saveDefault() {
    setError(null)
    setInfo(null)
    const q = parseQuota(defaultQuota)
    if (q === undefined) {
      setError('Enter a whole number of tokens, or leave it empty for unlimited.')
      return
    }
    try {
      await api('/api/admin/quotas/default', { method: 'PUT', body: { daily_token_quota: q } })
      setInfo('Default quota saved.')
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The quota could not be saved.')
    }
  }

  return (
    <div className="page">
      <h1>Usage and quotas</h1>
      <section className="card">
        <h2>Default daily quota</h2>
        <p className="muted">Tokens per user per day (UTC). Leave empty for unlimited. A run can exceed it by at most one answer.</p>
        <div className="row">
          <input aria-label="Default daily token quota" placeholder="Unlimited" value={defaultQuota} onChange={(e) => setDefaultQuota(e.target.value)} />
          <button className="primary" onClick={() => void saveDefault()}>
            Save default
          </button>
        </div>
      </section>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {info && <p role="status">{info}</p>}
      <h2>Last 30 days</h2>
      <table className="data-table">
        <thead>
          <tr>
            <th>User</th>
            <th>Answers</th>
            <th>Tokens</th>
            <th title="SDK estimate for runs on the Claude subscription; not billed per use">Estimated cost (USD)</th>
            <th title="Billed to a Claude Console API key before the switch to the subscription">Console cost (USD)</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {data?.users.map((r) => (
            <tr key={r.user_id ?? r.email}>
              <td>
                {r.email}
                {r.deleted && <span className="muted small"> (deleted)</span>}
              </td>
              <td>{fmt(r.runs)}</td>
              <td>{fmt(r.total_tokens)}</td>
              <td>{r.estimated_cost_usd.toFixed(2)}</td>
              <td>{r.cost_usd ? r.cost_usd.toFixed(2) : '—'}</td>
              <td>{!r.deleted && <button onClick={() => setSelected(r)}>Quota</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data && data.users.length === 0 && <p className="muted">No usage in this period.</p>}
      <p className="muted small">
        Estimated cost is what these runs would cost at API prices. Runs on the Claude subscription are covered by your
        plan and not billed per use. Console cost is historical usage billed to a Console API key.
      </p>
      {selected && (
        <UserQuotaEditor
          key={selected.user_id}
          row={selected}
          onSaved={() => {
            setInfo(`Quota saved for ${selected.email}.`)
            setSelected(null)
          }}
        />
      )}
    </div>
  )
}
