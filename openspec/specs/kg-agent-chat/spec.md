# kg-agent-chat Specification

## Purpose
Gives signed-in users a chat-style interface whose messages are instructions to the platform-hosted knowledge-graph agent. The agent answers by querying the GraphDB knowledge graph and explaining what it found.

## Requirements

### Requirement: Chat interface drives the hosted agent
The web interface SHALL present a chat layout: a conversation list, a message thread and an input box. Each submitted message SHALL be delivered as input to the platform's knowledge-graph agent for that user. The interface SHALL state that answers come from the knowledge graph agent.

#### Scenario: Ask a question
- **WHEN** a signed-in user types a question in a conversation while the platform license is connected and submits it
- **THEN** the message appears in the thread and an agent run starts for that user with the message as input

#### Scenario: Empty message
- **WHEN** the user submits an empty or whitespace-only message
- **THEN** no agent run starts

### Requirement: Questions span all available repositories
A conversation SHALL NOT be tied to a repository. For every prompt, the agent SHALL be able to query any available repository of the configured GraphDB endpoint. It SHALL decide which repository or repositories are relevant, and it SHALL be able to combine results from several repositories in one answer. Answers that draw on more than one repository SHALL say which data came from which.

#### Scenario: Question answered from the relevant repository
- **WHEN** a user asks a question whose answer lies in repository `projects`, without naming a repository
- **THEN** the agent finds that `projects` is relevant, queries it, and answers from its data

#### Scenario: Answer combines repositories
- **WHEN** a user asks a question that needs data from repositories `projects` and `people`
- **THEN** the agent queries both and its answer attributes each part to its repository

#### Scenario: User names a repository
- **WHEN** a user asks "In the people repository, who works at UPM?"
- **THEN** the agent queries the `people` repository

#### Scenario: Excluded repository
- **WHEN** a user asks about a repository the admin has made unavailable
- **THEN** the agent cannot query it and tells the user it is not available

### Requirement: Agent scope
The agent SHALL reach the knowledge graph only through the knowledge-graph MCP tools. Besides the read-only query tools, it SHALL have only the file tools described in `generated-files`. It SHALL NOT have shell, filesystem, web-browsing or code-execution tools. Answers about graph contents SHALL be grounded in tool results.

When the agent creates a file, its answer SHALL give the download link returned by the tool and say that the link expires after 48 hours. The agent SHALL NOT invent links.

#### Scenario: Request outside scope
- **WHEN** a user asks the agent to browse a website or run a shell command
- **THEN** the agent does not perform the action and explains that it can only work with the knowledge graph

#### Scenario: Grounded answer
- **WHEN** a user asks a factual question about entities in the graph
- **THEN** the agent queries the graph before answering, and the answer reflects the returned data or says that no matching data was found

#### Scenario: File requested
- **WHEN** a user asks for the result as a file
- **THEN** the agent creates it with a file tool and answers with the download link and its expiry

### Requirement: Streamed responses
The system SHALL stream agent output to the browser as it is produced, including partial text and status events. The first event SHALL be sent within 2 seconds of submission under normal load, not counting Anthropic API latency.

#### Scenario: Progressive rendering
- **WHEN** the agent produces a long answer
- **THEN** the text appears progressively in the thread rather than all at once at the end

### Requirement: Visible tool activity
Each knowledge-graph tool call the agent makes SHALL appear in the thread as a collapsible item. The item SHALL show the tool name, the repository it targeted, its input (such as the SPARQL query), its status, and a preview of the result, with tabular results shown as a table.

#### Scenario: Inspect a query
- **WHEN** the agent runs a SPARQL query during an answer
- **THEN** the thread shows a collapsed "Queried knowledge graph" item naming the repository, which expands to show the exact query and the result rows

#### Scenario: Failed query shown
- **WHEN** a tool call returns an error
- **THEN** the item is marked as failed and shows the error message

### Requirement: Conversation persistence and continuation
The system SHALL save each conversation (user messages, final agent responses and tool activity) for its owner. Reopening a conversation SHALL show its full history. A follow-up message SHALL continue it with the prior context available to the agent.

#### Scenario: Follow-up uses context
- **WHEN** a user asks "Which projects does Alice work on?" and then "Who funds the first one?" in the same conversation
- **THEN** the agent resolves "the first one" from the earlier answer

#### Scenario: Reopen after sign-out
- **WHEN** a user signs out, signs back in and opens an earlier conversation
- **THEN** the full message and tool-activity history is displayed

### Requirement: Conversation management
Users SHALL be able to start a new conversation, see their conversations newest first with an automatically derived title, rename them and delete them. Deletion SHALL remove the stored messages and the agent session state.

#### Scenario: Delete conversation
- **WHEN** a user deletes a conversation
- **THEN** it disappears from their list and its contents can no longer be retrieved through any API

### Requirement: Isolation between users
A user SHALL be able to list, read, continue, rename or delete only their own conversations. Agent context SHALL never include another user's messages or results.

#### Scenario: Access another user's conversation
- **WHEN** user B requests a conversation identifier that belongs to user A
- **THEN** the system responds with 404 and reveals nothing about it

### Requirement: Cancel a running answer
A user SHALL be able to stop an in-progress agent run. Stopping SHALL halt further model and tool calls promptly. Output produced so far SHALL be kept and marked as stopped.

#### Scenario: Stop generation
- **WHEN** a user clicks "Stop" while the agent is answering
- **THEN** streaming ends within a few seconds, no further tool calls are made, and the partial answer is saved with a "stopped" marker

### Requirement: Run limits
The system SHALL allow at most one active agent run per user at a time, cap the number of agent turns per run, and cap total concurrent runs platform-wide. Requests that exceed a limit SHALL be refused with a clear message, not queued silently.

#### Scenario: Second message while running
- **WHEN** a user submits a message while their previous run is still active
- **THEN** the new submission is refused with a message to wait or stop the current answer

#### Scenario: Turn cap reached
- **WHEN** a run reaches the maximum number of agent turns
- **THEN** the run ends, the partial answer is saved, and the user is told the turn limit was reached

### Requirement: Failure reporting
If an agent run fails (the knowledge graph is unavailable, the Anthropic API errors, or an internal error occurs), the user SHALL see an error message in the thread without secrets or stack traces, and the conversation SHALL remain usable.

#### Scenario: GraphDB down
- **WHEN** the knowledge graph cannot be reached during a run
- **THEN** the agent or the system reports that the knowledge graph is temporarily unavailable, and the user can send another message later in the same conversation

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

### Requirement: Hideable side panels
The chat page SHALL offer one control to hide and show the conversation list and another to hide and show the list of available knowledge graphs. When a panel is hidden, the conversation SHALL use the freed space. Each user's choice SHALL persist in their browser across reloads.

#### Scenario: Hide the conversation list
- **WHEN** the user activates "Hide chat list"
- **THEN** the conversation list disappears, the conversation widens, and the control becomes "Show chat list"

#### Scenario: Hide the knowledge graphs
- **WHEN** the user activates "Hide knowledge graphs"
- **THEN** the "Available knowledge graphs" panel disappears and the control becomes "Show knowledge graphs"

#### Scenario: Choice survives a reload
- **WHEN** the user hides both panels and reloads the page
- **THEN** both panels are still hidden

#### Scenario: Narrow screens
- **WHEN** the window is narrower than 900 px
- **THEN** the side panels and their controls are not shown
