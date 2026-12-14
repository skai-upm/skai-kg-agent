# generated-files Specification

## Purpose
Lets the agent hand users the files they ask for (query exports, RDF dumps, reports) through temporary public download links. The files are kept for 48 hours and then deleted automatically.

## Requirements

### Requirement: Agent-generated files
The agent SHALL be able to create files for the user with two tools:
- `export_query` runs a read-only SPARQL query on one repository and stores the complete result as a file.
  - SELECT results: CSV, TSV, JSON or XLSX.
  - CONSTRUCT and DESCRIBE results: Turtle, N-Triples, JSON-LD or RDF/XML.
- `create_file` stores text the agent provides. Allowed types: Markdown, plain text, CSV, TSV, JSON, Turtle, N-Triples, JSON-LD, RDF/XML and SPARQL. CSV content can also be stored as XLSX.

`export_query` SHALL apply the same read-only checks as `sparql_query`. An update query SHALL be refused as a write attempt, and no file SHALL be created. Export results SHALL be capped by configurable limits. When a cap is hit, the tool result SHALL say that the file is truncated.

#### Scenario: Export a full result
- **WHEN** a user asks "export every KPI with its value chain to Excel"
- **THEN** the agent calls `export_query` with a SELECT query and the `xlsx` format, the file holds every row up to the export limit, and the answer contains the file's download link

#### Scenario: Agent-written report
- **WHEN** a user asks for a summary report as a Markdown file
- **THEN** the agent calls `create_file` with the report text and gives the user the download link

#### Scenario: Write disguised as an export
- **WHEN** `export_query` receives a SPARQL Update
- **THEN** the call is refused with the write-refused error, no file is created, and the answer stops as for any other write attempt

#### Scenario: Wrong format for the query form
- **WHEN** a CONSTRUCT query is exported as CSV
- **THEN** the call returns an error that lists the formats allowed for that query form

### Requirement: Public download links
Every stored file SHALL get a download URL of the form `{PUBLIC_BASE_URL}/files/{token}/{filename}`. The token SHALL be a random value of at least 256 bits. Only a hash of the token SHALL be stored. Downloading SHALL NOT require a login.

The response SHALL:
- force a download (`Content-Disposition: attachment`);
- send `X-Content-Type-Options: nosniff`, a sandboxing Content-Security-Policy, `Referrer-Policy: no-referrer` and `X-Robots-Tag: noindex`;
- never be served as HTML.

An unknown, expired or deleted token SHALL return 404, with no hint as to which of these it is.

#### Scenario: Download without a session
- **WHEN** someone opens a valid download link in a browser that is not signed in
- **THEN** the file downloads with its name and type

#### Scenario: Guessing links
- **WHEN** a request uses a token that was never issued
- **THEN** the response is 404 and reveals nothing about other files

### Requirement: Temporary retention
A file SHALL expire 48 hours after it is created; the retention period is configurable. A periodic cleanup SHALL delete expired files from disk and from the database, and SHALL also run at startup. An expired file SHALL NOT be served, even if cleanup has not run yet. Deleting a conversation or a user SHALL delete the files created in it or by them.

#### Scenario: Expiry
- **WHEN** a link is opened 48 hours or more after the file was created
- **THEN** the response is 404, and the file is gone from disk after the next cleanup

### Requirement: File limits
The backend SHALL refuse a file that is larger than the maximum file size, or that would take the user beyond the maximum number of live files or the maximum total size. The refusal SHALL reach the agent as a tool error that names the limit. Filenames SHALL be reduced to a safe base name with an allowed extension.

#### Scenario: Too large
- **WHEN** an export would exceed the maximum file size
- **THEN** no file is stored and the tool error tells the agent to narrow the query
