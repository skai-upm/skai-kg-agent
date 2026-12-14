// A small SPARQL highlighter (keywords, variables, IRIs, prefixed names, strings, comments).
// It produces React text nodes, so the query is never injected as HTML.

const KEYWORDS = new Set(
  (
    'select distinct reduced where filter optional union minus graph service bind values as from named ' +
    'construct describe ask prefix base order by group having limit offset asc desc not exists in a ' +
    'count sum min max avg sample group_concat str lang langmatches datatype bound iri uri regex contains ' +
    'strstarts strends lcase ucase if coalesce true false'
  ).split(' '),
)

const TOKEN =
  /(#[^\n]*)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(<[^>\s]*>)|([?$][A-Za-z_][\w]*)|([A-Za-z_][\w-]*:[\w-]*)|([A-Za-z_][\w]*)/g

export function SparqlCode({ query }: { readonly query: string }) {
  const parts: React.ReactNode[] = []
  let last = 0
  let i = 0
  for (const m of query.matchAll(TOKEN)) {
    const idx = m.index ?? 0
    if (idx > last) parts.push(query.slice(last, idx))
    const [text, comment, str, iri, variable, pname, word] = m
    let cls: string | null = null
    if (comment) cls = 'tok-comment'
    else if (str) cls = 'tok-string'
    else if (iri) cls = 'tok-iri'
    else if (variable) cls = 'tok-var'
    else if (pname) cls = 'tok-pname'
    else if (word && KEYWORDS.has(word.toLowerCase())) cls = 'tok-kw'
    parts.push(cls ? <span key={i++} className={cls}>{text}</span> : text)
    last = idx + text.length
  }
  if (last < query.length) parts.push(query.slice(last))
  return (
    <pre className="code sparql" aria-label="SPARQL query">
      <code>{parts}</code>
    </pre>
  )
}
