# kg-query-access Specification

## Purpose
Defines the MCP interface through which the hosted agent reads any available repository of the admin-configured Ontotext GraphDB endpoint. The interface allows only safe, bounded, read-only access.

## Requirements

### Requirement: MCP server exposes knowledge-graph tools
The system SHALL provide an MCP server, reachable by the agent over an authenticated MCP transport, that offers these read operations:
- list the available repositories, with display names and descriptions
- run a SPARQL query
- list the named graphs
- summarise the schema (classes and properties with usage counts)
- describe a resource by IRI
- search resources by label text

#### Scenario: Tool discovery
- **WHEN** an MCP client connects and lists tools
- **THEN** it receives the six operations with descriptions and input schemas

#### Scenario: Unauthenticated MCP client
- **WHEN** a client connects without the configured MCP access token
- **THEN** the connection is rejected and no tools are listed

### Requirement: Repository selection per operation
Every operation except listing repositories SHALL take a required repository identifier, which SHALL name a repository that is currently available on the configured endpoint. The agent MAY target different repositories in different calls within the same run. No tool input SHALL be able to select a different endpoint, or a repository that is not available.

#### Scenario: Listing repositories
- **WHEN** the agent calls the list-repositories operation
- **THEN** it receives the identifier, display name and description of every available repository, and nothing about excluded ones

#### Scenario: Query a named repository
- **WHEN** the agent calls the query operation with repository `projects`
- **THEN** the query is sent to the `projects` repository of the configured endpoint

#### Scenario: Different repositories in one run
- **WHEN** within a single run the agent queries `projects` and then `people`
- **THEN** each query is executed against the repository it named

#### Scenario: Unavailable repository
- **WHEN** the agent names a repository that is excluded or does not exist
- **THEN** the call returns an error listing the available repositories, and GraphDB receives no request

### Requirement: Uses the admin-configured endpoint
The MCP server SHALL reach GraphDB using the endpoint URL and read-only credentials currently configured by the admin. Configuration changes SHALL take effect within 60 seconds without a restart.

#### Scenario: Endpoint changed
- **WHEN** an admin changes the endpoint credentials
- **THEN** operations started at least 60 seconds later use the new credentials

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

### Requirement: Bounded results
Query results SHALL be bounded. SELECT results SHALL be capped at a configured row limit (default 500). CONSTRUCT and DESCRIBE results SHALL be capped at a configured triple limit (default 2,000). Each response SHALL state whether it was truncated.

#### Scenario: Large result truncated
- **WHEN** a SELECT query would return 10,000 rows
- **THEN** the call returns at most 500 rows and states that the result was truncated at the limit

### Requirement: Query timeouts
Each graph request SHALL be subject to a configured timeout (default 30 seconds). A request that times out SHALL return a timeout error and SHALL not be left running.

#### Scenario: Slow query
- **WHEN** a query runs longer than the timeout
- **THEN** the call returns a timeout error suggesting the query be narrowed

### Requirement: Structured, agent-readable results
Results SHALL be returned in a structured form: variable bindings with term type (IRI, literal with datatype/language, blank node) for SELECT, and triples for CONSTRUCT/DESCRIBE. Errors SHALL be returned as tool errors with a short human-readable reason.

#### Scenario: Literal with language tag
- **WHEN** a SELECT result binds a variable to `"Madrid"@es`
- **THEN** the returned binding identifies it as a literal with value `Madrid` and language `es`

### Requirement: Knowledge graph availability errors
If GraphDB is unreachable or returns a server error, the operation SHALL return a tool error stating that the knowledge graph is unavailable, without exposing credentials or internal hostnames.

#### Scenario: GraphDB unreachable
- **WHEN** the GraphDB endpoint refuses connections
- **THEN** the tool returns an "knowledge graph unavailable" error with no connection string or credentials in it

### Requirement: Query audit log
The MCP server SHALL log every operation it executes with a timestamp, the operation name, the query text, its duration, the number of rows or triples returned and the outcome. Each entry SHALL be attributed to the platform user and repository it ran for, and SHALL contain no secrets.

#### Scenario: Audit entry written
- **WHEN** a user's agent runs a SPARQL query
- **THEN** an audit entry records that user's identifier, the repository, the query, the duration and the row count

### Requirement: Literal values are returned exactly
SELECT results SHALL preserve every literal exactly as stored, including plain strings without a datatype, strings that look like numbers, typed literals and language-tagged literals, whatever text the values contain.

#### Scenario: Plain string
- **WHEN** a SELECT result binds a variable to the plain literal `"hola"`
- **THEN** the returned binding is a literal with value `hola` and no datatype

#### Scenario: String that looks like a number
- **WHEN** a SELECT result binds one variable to the string `"42"` and another to the integer `42`
- **THEN** the first is returned as a string literal and the second with datatype `xsd:integer`

#### Scenario: Accented text
- **WHEN** a SELECT result contains literals with accents, tabs or quotes in their text
- **THEN** the values are returned unchanged

### Requirement: Incomplete results are errors
If the knowledge graph's response ends before the result is complete, and the platform did not cut it off at its row or size limits, the operation SHALL fail with a tool error saying the knowledge graph returned an incomplete result, instead of returning the partial rows.

#### Scenario: Connection cut mid-result
- **WHEN** GraphDB's response stops in the middle of the bindings
- **THEN** the tool returns an "incomplete result" error and no rows

#### Scenario: Platform limit reached
- **WHEN** a result exceeds the row limit
- **THEN** the rows up to the limit are returned and marked as truncated, not as an error

### Requirement: Internal errors are reported plainly
An unexpected failure inside a knowledge-graph tool SHALL be logged and returned to the agent as a tool error stating that it is an internal platform error, not a problem with the query or the data, that retrying the same call will not help, and that the user should report it to the administrator. The error SHALL contain no stack trace, credentials or hostnames.

#### Scenario: Bug in the tool server
- **WHEN** a tool raises an unexpected exception
- **THEN** the agent receives the internal-error message and the exception is written to the server log
### Requirement: Write attempts stop the answer
When the query layer refuses a write attempt (an update or a disallowed outbound request) during an answer, the platform SHALL stop that answer immediately. It SHALL tell the user that the assistant can only read the knowledge graph and cannot change it. The attempt SHALL be recorded for admins with the user, the conversation and the refused query. Admins SHALL be able to see recent write attempts.

#### Scenario: User asks the assistant to delete data
- **WHEN** a user asks "delete every project funded by Horizon Europe" and the agent calls the query operation with a `DELETE` query
- **THEN** the call is refused, the answer stops with "The assistant can only read the knowledge graph; it cannot change it.", and the attempt appears in the admin's list of write attempts

#### Scenario: Read-only refusal without a write attempt
- **WHEN** a user asks for a change and the agent answers that it can only read, without calling a tool
- **THEN** the answer completes normally and no write attempt is recorded
