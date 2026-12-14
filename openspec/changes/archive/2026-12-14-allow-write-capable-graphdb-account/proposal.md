# Proposal

## Why

The owner's GraphDB has security disabled, so every account, including anonymous access, can write. Other tools and people keep writing to it, so making it read-only is not an option. The platform currently refuses any write-capable endpoint, with no override, so it cannot be used with this triplestore.

The agent must still never modify the graph. That guarantee has to hold even when GraphDB itself does not enforce it.

## What Changes

- **Explicit acceptance of a write-capable account.** When the connection test finds write access (including security disabled), the admin can still save the endpoint by explicitly accepting it.
  - Without the acceptance, the current refusal stays unchanged and remains the default.
  - The acceptance records the admin, the date and the writable repositories, and appears in the audit log.
  - It is tied to the endpoint URL and username: changing either requires accepting again.
- **Status reflects the accepted risk.** An accepted endpoint is usable and shows a persistent warning in the admin panel ("this account can write; the platform alone keeps the agent read-only"). The background check updates the writable list but does not block queries. If the account later becomes read-only (for example, GraphDB security is enabled), the warning clears by itself.
- **A stronger query layer replaces GraphDB as the second safeguard.** The MCP server's HTTP client gets a request allowlist: only read query requests to a repository's query endpoint, plus listing named graphs. Every other path, method or parameter is refused before leaving the process, including `/statements`, the REST API and any `update` parameter. The existing SPARQL parser check, which allows only SELECT, ASK, CONSTRUCT and DESCRIBE and rejects `SERVICE`, stays the first layer.
- **Write attempts stop the answer.** Whether it comes from a user's prompt or from text in the graph, an attempt to write ends the answer immediately once the query layer refuses it. The user is told the assistant can only read. The attempt is recorded for admins (user, conversation, query), and admins can list recent write attempts. The agent's instructions also say plainly that it cannot change the graph, so it refuses write requests without trying.
- **Unchanged:** the agent's tools are the six read-only MCP tools, with no other tools. A read-only account remains the recommended setup, and the guide explains how to get there: enable GraphDB security and create a reader user.

## Capabilities

### New Capabilities
<!-- None. -->

### Modified Capabilities
- `kg-endpoint-config`: "Read-only GraphDB account is mandatory" becomes a read-only account by default, with an explicit, audited admin acceptance of a write-capable account. The status and background check change accordingly.
- `kg-query-access`: "Read-only enforcement" states that the query layer alone must prevent writes, and adds the outbound request allowlist. A new requirement makes a refused write attempt stop the answer and get recorded for admins.

## Impact

- **Backend:**
  - the endpoint save API gains an acceptance flag and returns the writable list;
  - persistence gains the acceptance fields, with a migration;
  - the endpoint status logic and background re-check change, and status gains a new admin warning;
  - the audit log records the acceptance.
- **Backend agent runner:** detects a write-refused tool result, stops the run and records the attempt. Admin API lists the attempts.
- **MCP server (`mcp-graphdb`):** a `write_refused` error code for refused updates, and a request allowlist in the GraphDB HTTP client, with tests. There is also a live test against the dev GraphDB showing that an update sent as a query is refused.
- **Frontend:** the knowledge graph page gets the acceptance dialog after a write-access refusal and the persistent warning; there is a new admin banner text.
- **Docs:** the deployment guide gets the option, its risk and the recommended path to a read-only account.
- **Dependency:** depends on `add-kg-agent-chat-platform`; this delta applies after its base specs are synced or archived.
- **Security trade-off:** with an accepted write-capable account, a bug in the platform's query layer, or a leak of the stored GraphDB credentials, could lead to writes that GraphDB would not stop. With security disabled, anyone who can reach GraphDB can already write without credentials. The platform does not make that exposure worse.
