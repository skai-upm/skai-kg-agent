# platform-deployment Specification

## Purpose
This capability defines what the platform's deployment stack contains and starts, and what the deployment documentation must explain. The aim is that an owner can deploy the platform against their own GraphDB, with secrets they generate and understand.

## Requirements

### Requirement: The deployment stack never includes a GraphDB

The platform's deployment compose file SHALL define only the platform's own services: the backend, the MCP server and the database. It SHALL NOT define a GraphDB service, a GraphDB volume or a profile that starts one. The platform SHALL reach GraphDB only through the endpoint the administrator configures in the admin panel.

#### Scenario: Default start
- **WHEN** the owner starts the deployment stack
- **THEN** only the backend, MCP server and database containers start
- **AND** no GraphDB container or GraphDB volume is created

#### Scenario: No profile starts a GraphDB
- **WHEN** the deployment compose file is inspected with every profile enabled
- **THEN** it lists no GraphDB service

### Requirement: The end-to-end test stack brings its own GraphDB

The automated end-to-end suite SHALL run against a throwaway stack. That stack SHALL include its own GraphDB, declared only in the end-to-end test configuration, and seeded with sample data. The suite SHALL keep running in CI without any development profile.

#### Scenario: End-to-end run
- **WHEN** the end-to-end script runs on a machine with no other GraphDB
- **THEN** it starts the platform plus a test GraphDB, seeds the sample repositories and runs the journey
- **AND** it tears the stack down afterwards, unless asked to keep it

### Requirement: Deployment documentation explains every setting and secret

The deployment guide SHALL explain every value the owner sets in `.env`:
- what the value is for and how to generate it;
- whether it may change after the first start.

The guide SHALL also state:
- the owner generates the secrets on the server, separately from development;
- the Claude subscription token and the GraphDB credentials are not set in `.env`, because the administrator enters them in the admin panel and the platform stores them encrypted;
- there is no default administrator password, because the first administrator comes from the bootstrap values;
- how to reset an administrator password from the server.

The example environment file SHALL use the same generation commands as the guide.

#### Scenario: Owner prepares `.env`
- **WHEN** the owner follows the deployment guide
- **THEN** for each of `SECRETS_ENCRYPTION_KEY`, `SESSION_SECRET`, `MCP_TOKEN` and `POSTGRES_PASSWORD`, they find its purpose, a command that generates it, and what happens if it is changed or lost

#### Scenario: Owner looks for the administrator password
- **WHEN** the owner reads the guide to sign in for the first time
- **THEN** it says that the administrator's e-mail and password are the bootstrap values they set in `.env`, and that there is no default
- **AND** it gives the server command that resets an administrator's password

#### Scenario: Owner looks for where the Claude token goes
- **WHEN** the owner reads the guide's secrets section
- **THEN** it says that the Claude subscription token and the GraphDB credentials are entered in the admin panel, not in `.env`
