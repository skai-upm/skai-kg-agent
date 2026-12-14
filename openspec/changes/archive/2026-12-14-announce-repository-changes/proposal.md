# Proposal

> Retroactive record: this fix was implemented before this change was written, outside the OpenSpec workflow. The change documents it and its verification so that the specs match the code.

## Why

After the admin changed the GraphDB endpoint and its repositories, a user who continued an existing conversation got answers that ignored the new repositories. The agent said orca-graph, orca-validator and sonargraph "are not among the repositories I'm authorized to use". The system prompt already listed the current repositories, but the resumed conversation history carried earlier answers that named the old ones, and the model trusted the history over the prompt.

## What Changes

- Each conversation remembers a fingerprint of the repository list (ids, names, descriptions) that the agent last answered with.
- When a conversation continues and the list has changed since then, or the conversation predates the fingerprint, the user's next message reaches the agent prefixed with a platform notice. The notice says that the knowledge graph changed, that earlier answers may be wrong about repositories, and lists the repositories available now.
- The fingerprint is stored only after a run produced a real answer. A run that failed, including one that ended on an SDK error such as a rate limit, announces the change again next time.
  - The rate-limit case was found while applying this change and fixed then.
- The first message of a conversation never carries the notice.
- New database column `conversations.repos_fingerprint` (migration 0004).

## Capabilities

### New Capabilities
<!-- None -->

### Modified Capabilities
- `kg-agent-chat`: adds a requirement that continued conversations are told about repository changes.

## Impact

- **Backend:**
  - `app/models.py`, `alembic/versions/0004_conversation_repos_fingerprint.py`;
  - `app/agent/prompt.py`: `repos_fingerprint`, `repository_change_notice`;
  - `app/agent/runs.py`.
- **Tests:** `tests/test_agent.py`, `tests/test_migrations.py`.
- Users see no change in the interface. The notice is sent to the agent, not shown in the conversation.
