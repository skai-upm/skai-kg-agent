# Proposal

## Why

The knowledge graphs stored in GraphDB can currently be explored only by people who write SPARQL. We want a web platform where any authorised user can ask questions in natural language. A Claude agent hosted by the service would turn each question into SPARQL, run it against the graph through an MCP connection, and explain the results. The interface would look like a familiar LLM chat.

## What Changes

- New web platform (greenfield; the repository holds no application code yet):
  - **Backend**: a Python/FastAPI service that hosts the Claude agent (Claude Agent SDK), keeps users, platform settings and conversations, and streams agent output to the browser.
  - **Frontend**: a chat-style single-page app plus an admin panel. The chat looks like an LLM chat, but every message is input to the platform's graph agent, not to a general chatbot.
  - **GraphDB MCP server**: a separate MCP service that gives the agent **read-only** access to repositories of the configured Ontotext GraphDB endpoint (SPARQL queries plus helpers for exploring the schema).
- **Two roles**:
  - *Users* sign in with a platform login and password (custom auth) and chat with the agent.
  - The *superuser (admin)* also manages the platform:
    - creates, modifies, deactivates and deletes user accounts;
    - configures the GraphDB endpoint and describes its repositories (and can exclude any);
    - sets up the Anthropic license.
- **Anthropic license (platform-wide)**: the admin signs in to the organisation's **Claude Console** account (platform.claude.com) and connects an API key from it to the platform, using a guided flow in the admin panel. Every user's agent runs on that license. The platform records usage per user and enforces per-user limits the admin sets.
  - *Constraint recorded:* a Claude.ai consumer or subscription login (Pro/Max/Team) cannot power a third-party product's Agent SDK agent without Anthropic's approval. The license is therefore a Claude Console account and API key, not a Claude.ai login.
- **GraphDB endpoint**: one endpoint (base URL plus read-only credentials) set by the admin at runtime, with several repositories. **Any user prompt can be answered from any repository of that endpoint**: the agent discovers the repositories, decides which are relevant, and can combine several in one answer. The admin writes a description for each repository to guide the agent, and can exclude a repository from use.
- Each user has private chat history: conversations are listed, can be resumed with agent context, and can be deleted.
- Safety rails: the graph cannot be modified, the agent has no built-in filesystem, shell or web tools, and there are per-user run limits and quotas.

## Capabilities

The [owner's Claude subscription follow-up](../use-single-claude-code-subscription/proposal.md) replaces the Console authentication described here with the owner's own Claude subscription token, for personal use by the subscription holder only.

### New Capabilities
- `user-accounts`: Sign-in with login and password, sessions and logout, roles (user, admin), and admin management of accounts (create, modify, reset password, deactivate, delete).
- `anthropic-license`: The single platform-wide Anthropic license that the admin connects from the organisation's Claude Console account. Covers validation, confidential storage, status monitoring, per-user usage tracking and quotas.
- `kg-endpoint-config`: Admin configuration of the GraphDB endpoint (URL, read-only credentials, connection test), repository descriptions and exclusions.
- `kg-agent-chat`: Chat-style conversations with the hosted knowledge-graph agent, which answers each prompt from any relevant repository. Covers message submission, streamed responses, visible tool activity, conversation history, cancellation and isolation between users.
- `kg-query-access`: The MCP interface through which the agent lists and reads the endpoint's available repositories, including which operations it offers, enforcement of read-only access, result limits and error reporting.

### Modified Capabilities
<!-- None: the project has no existing specs. -->

## Impact

- **New code**: `backend/` (FastAPI app, admin API, agent runner, persistence), `frontend/` (chat SPA plus admin panel), `mcp-graphdb/` (MCP server), plus `docker-compose.yml` for local runs.
- **New dependencies**: `fastapi`, `uvicorn`, `sqlalchemy`, `alembic`, `argon2-cffi`, `cryptography`, `claude-agent-sdk` (which bundles the Claude Code CLI), `anthropic` (for license validation), `mcp`, `httpx`, `rdflib` (for classifying queries); a React and Vite frontend toolchain.
- **External systems**: the Anthropic API (called with the organisation's Claude Console API key), and an Ontotext GraphDB endpoint reached with a read-only GraphDB user.
- **Configuration and secrets**: the database URL, the master key that encrypts stored secrets (the license key and GraphDB credentials), the session secret, the internal MCP token, and the initial superuser bootstrap credentials. The GraphDB endpoint and the Anthropic license are set at runtime by the admin, not through environment variables.
- **Security surface**: the platform stores the organisation's API key and GraphDB credentials, gives the admin role privileged operations, and passes untrusted graph content to an LLM agent. The design covers all three.
