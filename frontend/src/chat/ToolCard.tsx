import type { ToolCall } from '../api'
import { SparqlCode } from './Sparql'

const LABELS: Record<string, string> = {
  sparql_query: 'Queried knowledge graph',
  list_repositories: 'Listed knowledge graphs',
  list_named_graphs: 'Listed named graphs',
  schema_summary: 'Read the schema',
  describe_resource: 'Described a resource',
  search_labels: 'Searched by name',
}

type Term = { type?: string; value?: string; lang?: string; datatype?: string }

function termText(t: unknown): string {
  if (t === null || t === undefined) return ''
  if (typeof t !== 'object') return String(t)
  const term = t as Term
  if (term.value === undefined) return JSON.stringify(t)
  return term.lang ? `${term.value} @${term.lang}` : term.value
}

function ResultTable({ columns, rows }: { readonly columns: string[]; readonly rows: Record<string, unknown>[] }) {
  return (
    <div className="table-wrap">
      <table className="result-table">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {columns.map((c) => (
                <td key={c} title={termText(r[c])}>
                  {termText(r[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ResultPreview({ preview }: { readonly preview: unknown }) {
  if (preview === null || preview === undefined) return null
  if (typeof preview === 'string') return <pre className="code">{preview}</pre>
  const p = preview as Record<string, unknown>
  const truncated = p.truncated === true || p.preview_truncated === true
  let body: React.ReactNode
  if (Array.isArray(p.rows) && Array.isArray(p.variables)) {
    body = (
      <>
        <p className="muted small">
          {String(p.row_count ?? p.rows.length)} row(s)
        </p>
        <ResultTable columns={p.variables as string[]} rows={p.rows as Record<string, unknown>[]} />
      </>
    )
  } else if (Array.isArray(p.triples)) {
    const rows = (p.triples as Record<string, unknown>[]).map((t) => ({ subject: t.s, predicate: t.p, object: t.o }))
    body = <ResultTable columns={['subject', 'predicate', 'object']} rows={rows} />
  } else if (typeof p.boolean === 'boolean') {
    body = <p>Answer: {p.boolean ? 'yes' : 'no'}</p>
  } else {
    body = <pre className="code">{JSON.stringify(preview, null, 2)}</pre>
  }
  return (
    <>
      {body}
      {truncated && <p className="muted small">Results were truncated.</p>}
    </>
  )
}

export function ToolCard({ call }: { readonly call: ToolCall }) {
  const label = LABELS[call.tool] ?? call.tool
  const query = typeof call.input?.query === 'string' ? (call.input.query as string) : null
  const otherInput = Object.fromEntries(Object.entries(call.input ?? {}).filter(([k]) => k !== 'query' && k !== 'repository'))
  const failed = call.status === 'failed' || call.is_error
  const statusText = call.status === 'running' ? 'running' : failed ? 'failed' : 'done'
  return (
    <details className={`tool-card ${failed ? 'tool-failed' : ''}`} data-testid="tool-card">
      <summary>
        <span className={`dot dot-${statusText}`} aria-hidden />
        <span className="tool-label">{label}</span>
        {call.repository && <span className="repo-chip">{call.repository}</span>}
        <span className="muted small">{statusText}</span>
      </summary>
      <div className="tool-body">
        {query && <SparqlCode query={query} />}
        {Object.keys(otherInput).length > 0 && <pre className="code">{JSON.stringify(otherInput, null, 2)}</pre>}
        {failed ? (
          <p className="error" role="alert">
            {typeof call.result_preview === 'string' ? call.result_preview : 'The tool call failed.'}
          </p>
        ) : (
          <ResultPreview preview={call.result_preview} />
        )}
      </div>
    </details>
  )
}
