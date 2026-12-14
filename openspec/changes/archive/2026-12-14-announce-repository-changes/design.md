# Design

## Context

The system prompt is rebuilt on every run with the current repository list. Conversations are resumed with their history, so earlier assistant answers that name old repositories stay in context.

## Decisions

- **D1. Fingerprint, not a list copy.**
  - The fingerprint is a sha256 over the sorted (id, display name, description) triples, stored in `conversations.repos_fingerprint`, a nullable 64-character column.
  - Description changes count too, because they change how the agent picks repositories.
  - *Alternative considered:* storing the list as JSON. It is bigger, and nothing needs the old list.
- **D2. Notice in the user turn, not in the system prompt.**
  - The notice is a `<platform_notice>` block prefixed to the user's message.
  - A message late in the history outweighs the system prompt for this model, so this is where the correction lands.
  - It is not stored in the visible message content.
- **D3. Store the fingerprint only after a real answer.**
  - The fingerprint is written when the run produced output and did not end on an SDK assistant error.
  - The SDK's synthetic error text, such as "Rate limited", counts as output for the recorder but is not an answer.
  - A failed run leaves the old value, so the notice is repeated next time.

## Risks / Trade-offs

- **[Trade-off]** The notice costs a few tokens on the first message after a change. → It is sent only once per change.
