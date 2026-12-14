## ADDED Requirements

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
