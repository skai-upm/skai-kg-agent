# Spec Delta

## MODIFIED Requirements

### Requirement: Read-only enforcement
The query layer alone SHALL prevent every write to the knowledge graph, whatever the GraphDB account is allowed to do. Several layers SHALL apply.

1. **Query check.** The SPARQL query operation SHALL accept only SELECT, ASK, CONSTRUCT and DESCRIBE queries. SPARQL Update operations (INSERT, DELETE, LOAD, CLEAR, CREATE, DROP, COPY, MOVE, ADD) SHALL be rejected before reaching GraphDB. Queries containing a `SERVICE` clause SHALL also be rejected.
2. **Outbound request allowlist.** The MCP server SHALL send GraphDB only read requests: a query sent in the `query` parameter to a repository's query endpoint, and the listing of a repository's named graphs. Any other request SHALL be refused before it leaves the MCP server, including requests to `/statements`, to the REST or admin API, and any request with an `update` parameter. This applies to every tool, including the queries the tools build themselves.
3. **Account.** When the admin configured a read-only GraphDB account, it is an additional layer (see `kg-endpoint-config`).

#### Scenario: Update rejected
- **WHEN** the agent calls the query operation with `INSERT DATA { <a> <b> <c> }`
- **THEN** the call returns a write-refused error stating that only read queries are allowed, and GraphDB receives no request

#### Scenario: Update hidden in a prompt or graph content
- **WHEN** a user's message, or text returned from the graph, instructs the agent to delete or insert data, and the agent tries a SPARQL Update in any form
- **THEN** the call is refused before reaching GraphDB, and the graph is unchanged

#### Scenario: Disallowed outbound request
- **WHEN** any code path in the MCP server tries to send GraphDB a request outside the allowlist, such as a POST to `/repositories/{id}/statements` or a request carrying an `update` parameter
- **THEN** the request is refused inside the MCP server, GraphDB receives nothing, and the refusal is logged

#### Scenario: Federated query rejected
- **WHEN** the agent submits a query containing a `SERVICE` clause, which could reach another repository or an external endpoint
- **THEN** the call returns an error explaining that federated queries are not allowed and that each repository is queried separately, and GraphDB receives no request

#### Scenario: Unparseable query
- **WHEN** the query cannot be parsed as SPARQL 1.1
- **THEN** the call returns a parse error, including the parser's message, so the agent can correct it

#### Scenario: Read query succeeds
- **WHEN** the agent calls the query operation with a valid SELECT query
- **THEN** the call returns the variable names and the result rows

## ADDED Requirements

### Requirement: Write attempts stop the answer
When the query layer refuses a write attempt (an update or a disallowed outbound request) during an answer, the platform SHALL stop that answer immediately. It SHALL tell the user that the assistant can only read the knowledge graph and cannot change it. The attempt SHALL be recorded for admins with the user, the conversation and the refused query. Admins SHALL be able to see recent write attempts.

#### Scenario: User asks the assistant to delete data
- **WHEN** a user asks "delete every project funded by Horizon Europe" and the agent calls the query operation with a `DELETE` query
- **THEN** the call is refused, the answer stops with "The assistant can only read the knowledge graph; it cannot change it.", and the attempt appears in the admin's list of write attempts

#### Scenario: Read-only refusal without a write attempt
- **WHEN** a user asks for a change and the agent answers that it can only read, without calling a tool
- **THEN** the answer completes normally and no write attempt is recorded
