# Proposal

## Why

Users want to take results out of the chat: a full list of KPIs as a spreadsheet, a CONSTRUCT result as Turtle, or a short report. Today the agent can only answer in the chat window. Copying a long Markdown table is slow, and a query result is capped at a few hundred rows.

## What Changes

- **The agent can generate files.** Two new tools are added to the knowledge-graph MCP server:
  - `export_query` runs a read-only SPARQL query and writes the whole result straight to a file. The data never passes through the model, so exports can be much larger than chat answers.
    - SELECT results can be exported as CSV, TSV, JSON or XLSX.
    - CONSTRUCT and DESCRIBE results can be exported as Turtle, N-Triples, JSON-LD or RDF/XML.
  - `create_file` saves content the agent writes itself, such as a Markdown report or a small CSV, as a file. CSV content can also be saved as XLSX.
  - Neither tool changes the knowledge graph. `export_query` goes through the same read-only checks as `sparql_query`.
- **Download links.** Every generated file gets a public download link. Opening it needs no login. The link contains a random, unguessable token, and anyone who has it can download the file.
  - The agent gives the user the link as a Markdown link and says it expires after 48 hours.
  - Files are always downloaded, never displayed by the browser.
- **Temporary storage.** Files are stored by the backend and deleted automatically 48 hours after they are created. After that the link returns "not found". Deleting a conversation or a user also deletes their files.
- **Limits.** These limits are configurable:
  - a maximum file size, 25 MB by default;
  - a maximum number of live files per user, 100 by default;
  - a maximum total size per user, 500 MB by default.
  When a limit is reached the tool returns a clear error, and the agent relays it.
- **Agent scope.** The agent still has no shell, filesystem, web or code-execution tools. File creation is a platform tool that only stores bytes for download.

## Capabilities

### New Capabilities
- `generated-files`: agent-generated files, their public download links, the 48-hour retention with automatic deletion, and the limits.

### Modified Capabilities
- `kg-agent-chat`: "Agent scope" now allows the file tools. The agent gives users the download link of every file it creates.

## Impact

- **MCP server (`mcp-graphdb`):**
  - the `export_query` and `create_file` tools;
  - serializers for CSV, TSV, JSON, XLSX and the RDF formats;
  - an upload client to the backend's internal API;
  - export limits.
  - New dependency: `openpyxl`.
- **Backend:**
  - a `generated_files` table, with a migration;
  - an internal upload endpoint, authenticated with the existing MCP token;
  - the public download endpoint, `GET /files/{token}/{filename}`;
  - a periodic cleanup task;
  - `PUBLIC_BASE_URL` and the file limit settings.
  - The agent's options add the new tools and a conversation header, and the system prompt is updated.
- **Frontend:** none required. Links in answers already open in a new tab.
- **Docs:** the deployment guide covers `PUBLIC_BASE_URL`, the limits, and the fact that links are public.
- **Dependency:** applies after `add-kg-agent-chat-platform`.
