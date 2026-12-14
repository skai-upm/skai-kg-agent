# Tasks

## 1. JSON results

- [x] 1.1 Add `binding_json` in `terms.py`, and `BindingsReader` plus JSON `select()` with the row and byte caps and incomplete-result detection in `graphdb.py`. Remove the TSV parser. Verify with `pytest tests/test_select_json.py` in `mcp-graphdb/` (plain strings, accented text and types under any chunking, caps, cut-off response, empty result).
- [x] 1.2 Switch the test fakes to SPARQL JSON (`tests/fakes.py`, `test_clients.py`, `test_allowlist.py`). Verify that the full `mcp-graphdb` suite passes.

## 2. Internal errors

- [x] 2.1 Add the catch-all with `INTERNAL_ERROR` in `server.py`. Verify with `pytest tests/test_server_http.py -k unexpected_errors`.

## 3. Integration check

- [x] 3.1 With the dev GraphDB running, run `GRAPHDB_URL=http://localhost:7200 pytest tests/integration` in `mcp-graphdb/`, including `test_plain_string_results_from_real_graphdb`, and confirm that it passes.
