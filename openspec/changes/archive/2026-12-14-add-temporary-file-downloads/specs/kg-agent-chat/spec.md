# Spec Delta

## MODIFIED Requirements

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
