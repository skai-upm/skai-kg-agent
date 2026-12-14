# Proposal

> Retroactive record: this feature was implemented before this change was written, outside the OpenSpec workflow. The change documents it and its verification so that the specs match the code.

## Why

The chat page always shows two side panels, the conversation list and "Available knowledge graphs". Together they take about 540 px, which leaves little room for wide answers such as tables and query cards. Users want to hide either panel when they do not need it.

## What Changes

- Two toggle buttons above the conversation: the left one hides or shows the conversation list, and the right one hides or shows "Available knowledge graphs".
- The conversation takes the freed width.
- The choice is remembered in the browser across reloads and visits.
- On narrow screens (below 900 px) the panels were already hidden, so the buttons are not shown there.

## Capabilities

### New Capabilities
<!-- None -->

### Modified Capabilities
- `kg-agent-chat`: adds a requirement for hiding the side panels.

## Impact

- **Frontend:** `frontend/src/chat/ChatPage.tsx`, `frontend/src/index.css`.
- **Tests:** `frontend/src/test/chat.test.tsx`, plus a step in `e2e/tests/journey.spec.ts`.
