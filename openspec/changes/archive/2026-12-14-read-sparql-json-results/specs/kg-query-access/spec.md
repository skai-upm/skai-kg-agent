## ADDED Requirements

### Requirement: Literal values are returned exactly
SELECT results SHALL preserve every literal exactly as stored, including plain strings without a datatype, strings that look like numbers, typed literals and language-tagged literals, whatever text the values contain.

#### Scenario: Plain string
- **WHEN** a SELECT result binds a variable to the plain literal `"hola"`
- **THEN** the returned binding is a literal with value `hola` and no datatype

#### Scenario: String that looks like a number
- **WHEN** a SELECT result binds one variable to the string `"42"` and another to the integer `42`
- **THEN** the first is returned as a string literal and the second with datatype `xsd:integer`

#### Scenario: Accented text
- **WHEN** a SELECT result contains literals with accents, tabs or quotes in their text
- **THEN** the values are returned unchanged

### Requirement: Incomplete results are errors
If the knowledge graph's response ends before the result is complete, and the platform did not cut it off at its row or size limits, the operation SHALL fail with a tool error saying the knowledge graph returned an incomplete result, instead of returning the partial rows.

#### Scenario: Connection cut mid-result
- **WHEN** GraphDB's response stops in the middle of the bindings
- **THEN** the tool returns an "incomplete result" error and no rows

#### Scenario: Platform limit reached
- **WHEN** a result exceeds the row limit
- **THEN** the rows up to the limit are returned and marked as truncated, not as an error

### Requirement: Internal errors are reported plainly
An unexpected failure inside a knowledge-graph tool SHALL be logged and returned to the agent as a tool error stating that it is an internal platform error, not a problem with the query or the data, that retrying the same call will not help, and that the user should report it to the administrator. The error SHALL contain no stack trace, credentials or hostnames.

#### Scenario: Bug in the tool server
- **WHEN** a tool raises an unexpected exception
- **THEN** the agent receives the internal-error message and the exception is written to the server log
