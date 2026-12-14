# Design

## Context

`select()` streamed GraphDB's TSV output and parsed it with rdflib's TSV parser, under row and byte caps. GraphDB serialises plain literals in TSV without quotes, which rdflib cannot parse.

## Decisions

- **D1. SPARQL JSON over CSV or XML.**
  - JSON carries the term type explicitly (`uri`, `bnode`, `literal` with `datatype` or `xml:lang`).
  - Every SPARQL 1.1 endpoint supports it.
  - *Alternatives considered:*
    - CSV loses term types;
    - XML is heavier to parse incrementally;
    - fixing up GraphDB's TSV is ambiguous, because a bare `42` can be the string or the number.
- **D2. An incremental reader instead of loading the whole document.**
  - `BindingsReader` reads the `head.vars`, finds the `bindings` array, and uses `JSONDecoder.raw_decode` to emit each complete binding object as soon as its bytes have arrived.
  - This keeps the row and byte caps meaningful on large results.
  - A stream that ends inside the array is detected as incomplete.
- **D3. Catch-all in the tool wrapper.** `KGToolError` keeps its own message. Any other exception is logged with its traceback and replaced by a fixed `INTERNAL_ERROR` text, so nothing internal leaks to the agent.

## Risks / Trade-offs

- **[Trade-off]** JSON is larger on the wire than TSV. → The byte cap already bounds it, and the measured cost on the user's GraphDB was negligible.
