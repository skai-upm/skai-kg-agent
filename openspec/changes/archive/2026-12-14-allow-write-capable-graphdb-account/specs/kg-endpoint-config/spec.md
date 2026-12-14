# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Read-only GraphDB account is mandatory`
- TO: `### Requirement: Read-only GraphDB account by default, write-capable only by explicit acceptance`

## MODIFIED Requirements

### Requirement: Admin configures the GraphDB endpoint
An admin SHALL be able to set the GraphDB endpoint's base URL and the credentials of a GraphDB account: a username and password, or none for an open endpoint. A read-only account is recommended; a write-capable account requires explicit acceptance (see the requirement on read-only accounts). Only one endpoint SHALL be configured at a time. Users without the admin role SHALL have no access to this configuration.

#### Scenario: Save endpoint
- **WHEN** an admin saves a base URL and read-only credentials that pass the connection test
- **THEN** the endpoint is stored and the system lists the repositories available on it

#### Scenario: Non-admin access
- **WHEN** a `user` account requests the endpoint configuration
- **THEN** the system responds with 403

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
