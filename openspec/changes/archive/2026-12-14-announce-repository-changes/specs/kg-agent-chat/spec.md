## ADDED Requirements

### Requirement: Continued conversations learn about repository changes
When a user continues a conversation and the set of available repositories (ids, display names or descriptions) differs from the one the agent last answered with in that conversation, the agent SHALL be told, with the user's next message, that the knowledge graph changed, that earlier answers may be outdated, and which repositories are available now.

#### Scenario: Repositories changed between two messages
- **WHEN** a user continues a conversation after the admin made new repositories available
- **THEN** the agent receives a notice listing the current repositories together with the user's message
- **AND** the agent can query the new repositories in its answer

#### Scenario: Conversation from before the platform tracked repositories
- **WHEN** a user continues a conversation that has no record of the repositories it was answered with
- **THEN** the agent receives the notice with the current repositories

#### Scenario: Nothing changed
- **WHEN** a user continues a conversation and the repositories are unchanged
- **THEN** the agent receives the user's message without a notice

#### Scenario: First message
- **WHEN** a user sends the first message of a conversation
- **THEN** no notice is added, because the system prompt already lists the current repositories

#### Scenario: Failed run
- **WHEN** the run that followed a notice failed without answering, for example on a rate limit
- **THEN** the next message carries the notice again
