# kg-endpoint-config Specification

## Purpose
Lets the platform admin configure, at runtime, the single Ontotext GraphDB endpoint that the agent reads from, and describe its repositories so that the agent can choose among them. The admin can also exclude repositories.

## Requirements

### Requirement: Admin configures the GraphDB endpoint
An admin SHALL be able to set the GraphDB endpoint's base URL and the credentials of a GraphDB account: a username and password, or none for an open endpoint. A read-only account is recommended; a write-capable account requires explicit acceptance (see the requirement on read-only accounts). Only one endpoint SHALL be configured at a time. Users without the admin role SHALL have no access to this configuration.

#### Scenario: Save endpoint
- **WHEN** an admin saves a base URL and read-only credentials that pass the connection test
- **THEN** the endpoint is stored and the system lists the repositories available on it

#### Scenario: Non-admin access
- **WHEN** a `user` account requests the endpoint configuration
- **THEN** the system responds with 403

### Requirement: Connection test
Saving the endpoint SHALL require a successful connection test that lists the repositories on the endpoint with the given credentials. Admins SHALL be able to rerun the test at any time and see a clear outcome: success with the repository count, an authentication failure, the endpoint being unreachable, or the URL not being a GraphDB endpoint.

#### Scenario: Wrong credentials
- **WHEN** an admin saves an endpoint whose credentials GraphDB rejects
- **THEN** nothing is saved and the admin sees an authentication failure

#### Scenario: Unreachable endpoint
- **WHEN** the URL cannot be reached
- **THEN** nothing is saved and the admin sees that the endpoint is unreachable

### Requirement: Read-only GraphDB account by default, write-capable only by explicit acceptance
By default, the system SHALL refuse to save endpoint credentials when the connection test shows that the account can write to any repository. This includes an endpoint with GraphDB security disabled. The refusal SHALL list the writable repositories.

An admin MAY save such an endpoint only by explicitly accepting write access in the same request. The acceptance SHALL:
- record the admin, the time and the writable repositories, in the platform settings and in the audit log;
- be bound to the endpoint's base URL and username: changing either SHALL require a new acceptance.

While a write-capable account is accepted:
- the endpoint SHALL be usable;
- admins SHALL see a persistent warning that the account can write and that only the platform keeps the agent read-only;
- the background check SHALL update the writable list without blocking queries.

If the account is later found to be read-only, the acceptance and the warning SHALL be cleared. If a non-accepted, saved account gains write access, the system SHALL stop all knowledge-graph queries until the admin supplies read-only credentials or accepts write access, and SHALL show the admin the reason. Read-only enforcement in the query layer SHALL apply in every case.

#### Scenario: Write-capable account supplied without acceptance
- **WHEN** an admin saves credentials that GraphDB reports as having write access to any repository, without accepting write access
- **THEN** nothing is saved, and the admin sees the writable repositories and the option to accept write access

#### Scenario: Unsecured endpoint accepted
- **WHEN** an admin saves an endpoint whose GraphDB security is disabled and explicitly accepts write access
- **THEN** the endpoint is saved and usable, the audit log records the acceptance with the writable repositories, and admins see the persistent warning

#### Scenario: Endpoint or account changed after acceptance
- **WHEN** an admin saves a different base URL or username for a write-capable account without accepting again
- **THEN** nothing is saved and the write-access refusal is shown

#### Scenario: Accepted account becomes read-only
- **WHEN** a test of an accepted endpoint finds that the account can no longer write
- **THEN** the acceptance is cleared and the warning disappears

#### Scenario: Account gains write access later
- **WHEN** the background check finds that a saved account without an acceptance can now write to a repository
- **THEN** all knowledge-graph queries are refused with "knowledge graph unavailable" until read-only credentials are saved or write access is accepted, and admins see a banner explaining why

### Requirement: Credential confidentiality
The GraphDB password SHALL be encrypted at rest, SHALL never be returned to clients after saving (only "password set" is shown), and SHALL never appear in logs, errors or agent-visible content.

#### Scenario: View endpoint settings
- **WHEN** an admin views the endpoint configuration
- **THEN** they see the URL, the username and "password set", but never the password

### Requirement: Repository availability and descriptions
All repositories that the configured account can read on the endpoint SHALL be available to the agent by default, including ones discovered later. Admins SHALL be able to exclude a repository, which makes it unavailable to the agent, and to give each repository a display name and a short description of its contents. The agent uses these descriptions to decide which repositories to query, and users can see the list of available knowledge graphs.

#### Scenario: New repository discovered
- **WHEN** a connection test finds a repository that was not known before
- **THEN** it is available to the agent immediately, with its GraphDB id as its display name until the admin edits it

#### Scenario: Describe a repository
- **WHEN** an admin sets repository `projects` to display name "Research projects" with a description
- **THEN** the agent's repository list and the users' list of available knowledge graphs show that name and description

#### Scenario: Disabled repository not queryable
- **WHEN** an agent run attempts to query a repository the admin has excluded
- **THEN** the query is refused and GraphDB receives no request

### Requirement: Changes apply to new runs
Changes to the endpoint, to repository availability or to descriptions SHALL take effect within 60 seconds, without restarting any service. Existing conversations SHALL stay readable and usable. Later prompts in them SHALL simply no longer reach an excluded repository.

#### Scenario: Repository excluded after use
- **WHEN** an admin excludes a repository that earlier answers in a conversation used, and the user then asks a follow-up
- **THEN** the conversation history stays visible, a run starts, and the agent can no longer query the excluded repository and says so if it is needed

### Requirement: Not configured state
While no endpoint is configured, or no repository is available, users SHALL see that no knowledge graph is available yet and SHALL be unable to send messages. Admins SHALL see a link to the endpoint settings.

#### Scenario: Fresh install
- **WHEN** a user signs in before any endpoint is configured
- **THEN** the chat shows "No knowledge graph is available yet. Contact your administrator." and the message input is disabled
