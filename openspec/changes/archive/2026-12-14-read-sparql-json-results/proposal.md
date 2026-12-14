# Proposal

> Retroactive record: this fix was implemented before this change was written, outside the OpenSpec workflow. The change documents it and its verification so that the specs match the code.

## Why

SELECT queries that returned plain text values failed. GraphDB (RDF4J) writes plain string literals in its TSV results without quotes (`hola` instead of `"hola"`), and the TSV parser rejected them with a parse error. Even when parsing succeeded, the TSV form is ambiguous: an unquoted `42` could be the string "42" or the number 42. Separately, unexpected errors inside the tool server reached the agent as an opaque failure, so the agent guessed at causes in the query or the data.

## What Changes

- The MCP server requests SELECT results as SPARQL JSON (`application/sparql-results+json`) instead of TSV.
  - It reads them incrementally, so the existing row and byte caps still apply while streaming.
  - Every term keeps its exact type: IRI, blank node, or literal with its datatype or language tag.
- A response that ends before the results are complete, and was not cut off by the caps, is reported as "the knowledge graph returned an incomplete result". It is not returned as a partial result.
- Unexpected errors inside a tool are logged and reported to the agent as an internal platform error. The message says it is not a problem with the query or the data, that retrying will not help, and to tell the user to report it to the administrator.

## Capabilities

### New Capabilities
<!-- None -->

### Modified Capabilities
- `kg-query-access`: adds requirements for faithful literal values, incomplete results and internal errors.

## Impact

- **mcp-graphdb:**
  - `graphdb.py`: `BindingsReader`; `select()` over JSON; the TSV parser removed;
  - `terms.py`: `binding_json`;
  - `server.py`: `INTERNAL_ERROR`.
- **Tests:**
  - `tests/test_select_json.py`;
  - fakes switched to JSON in `tests/fakes.py`, `test_clients.py` and `test_allowlist.py`;
  - `test_server_http.py`;
  - live `tests/integration/test_write_barrier_live.py`.
- No change for the agent's tools or arguments: results come back in the same structured form.
