import { useEffect, useState } from 'react'
import { api } from '../api'
import { fmt } from '../format'

type MyUsage = {
  totals: { runs: number; total_tokens: number; cost_usd: number; estimated_cost_usd: number }
  days: { date: string; runs: number; total_tokens: number }[]
  quota: { daily_token_quota: number | null; used_today: number; resets_at: string }
}

export default function MyUsagePage() {
  const [u, setU] = useState<MyUsage | null>(null)
  useEffect(() => {
    api<MyUsage>('/api/me/usage').then(setU).catch(() => setU(null))
  }, [])
  if (!u) return <p className="muted pad">Loading…</p>
  const q = u.quota
  const pct = q.daily_token_quota ? Math.min(100, Math.round((q.used_today / q.daily_token_quota) * 100)) : null
  return (
    <div className="page narrow">
      <h1>My usage</h1>
      <section className="card">
        <h2>Today</h2>
        <p>
          {fmt(q.used_today)} tokens used
          {q.daily_token_quota !== null ? ` of ${fmt(q.daily_token_quota)}` : ' (no daily limit)'}.
        </p>
        {pct !== null && (
          <div className="meter" role="meter" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Daily quota used">
            <div style={{ width: `${pct}%` }} />
          </div>
        )}
        <p className="muted small">The allowance resets at {new Date(q.resets_at).toLocaleString()}.</p>
      </section>
      <section className="card">
        <h2>Last 30 days</h2>
        <p>
          {fmt(u.totals.runs)} answers · {fmt(u.totals.total_tokens)} tokens · estimated cost{' '}
          <span data-testid="estimated-cost">${u.totals.estimated_cost_usd.toFixed(2)}</span>
        </p>
        <p className="muted small">The estimate is at API prices; runs on the Claude subscription are covered by the plan.</p>
        <table className="data-table">
          <thead>
            <tr>
              <th>Day</th>
              <th>Answers</th>
              <th>Tokens</th>
            </tr>
          </thead>
          <tbody>
            {u.days.map((d) => (
              <tr key={d.date}>
                <td>{d.date}</td>
                <td>{fmt(d.runs)}</td>
                <td>{fmt(d.total_tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}
