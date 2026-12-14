# Spec Delta

## Purpose

Lets the platform admin connect the organisation's Claude Console account, through an API key created in it, as the single license that powers every user's agent. The platform keeps that key confidential and accounts for usage per user.

## ADDED Requirements

### Requirement: Guided license setup from the Claude Console account
The admin panel SHALL provide a license setup flow that:
1. explains that a Claude Console (API) account is required and that a Claude.ai subscription login cannot be used;
2. opens the Claude Console sign-in and API-key page in a new tab;
3. accepts the API key the admin creates there.

Users without the admin role SHALL have no access to this flow.

#### Scenario: Admin starts setup
- **WHEN** an admin opens the license settings while no license is connected
- **THEN** they see the explanation, a "Sign in to Claude Console" link that opens the Console's API-key page, and a field to paste the key

#### Scenario: Non-admin access
- **WHEN** a `user` account requests the license settings or API
- **THEN** the system responds with 403

### Requirement: License validation before storage
Before storing a submitted key, the system SHALL validate it with a lightweight authenticated call to the Anthropic API, and SHALL store only keys that validate. Validating SHALL consume no model tokens.

#### Scenario: Valid key
- **WHEN** the admin submits a key that the Anthropic API accepts
- **THEN** it is stored as the platform license and the status shows "connected"

#### Scenario: Invalid key
- **WHEN** the admin submits a key that the Anthropic API rejects as unauthenticated
- **THEN** nothing is stored and the admin sees that the key was rejected

#### Scenario: Anthropic API unreachable
- **WHEN** validation cannot reach the Anthropic API
- **THEN** nothing is stored and the admin is told to retry

### Requirement: License confidentiality
The license key SHALL be encrypted at rest with a key held outside the database. It SHALL never be returned to any client after it is saved, and SHALL never appear in logs, error messages, transcripts or agent-visible content. The admin panel SHALL show only a masked form (last 4 characters), when it was connected and by whom.

#### Scenario: Viewing license status
- **WHEN** an admin views the license settings
- **THEN** the response contains the status, the masked key, the connection date and the connecting admin, and does not contain the full key

#### Scenario: Database exposure
- **WHEN** the settings table is read without the encryption key
- **THEN** the license key cannot be recovered from it

### Requirement: Single license powers all agent runs
Every agent run, for any user, SHALL use the platform license. Users SHALL NOT be asked for, and SHALL NOT be able to supply, their own Anthropic credentials. When no license is connected, or the license needs attention, no agent run SHALL start. Users SHALL see that the service is not configured and that they should contact an administrator, and admins SHALL additionally see a link to the license settings.

#### Scenario: No license connected
- **WHEN** a user sends a chat message while no license is connected
- **THEN** no run starts and the user sees "The assistant is not configured yet. Contact your administrator."

### Requirement: Replace and remove the license
An admin SHALL be able to replace the license key, which goes through the same validation, or remove it. Removal SHALL delete the stored ciphertext. Runs already in progress SHALL finish on the key they started with, and runs started afterwards SHALL use the new state.

#### Scenario: Replace key
- **WHEN** an admin replaces the license with a new valid key
- **THEN** subsequent runs use the new key and the masked value updates

### Requirement: License health monitoring
If the Anthropic API rejects the license during a run, the system SHALL end that run, mark the license "needs attention", show users a generic "assistant temporarily unavailable" error, and show admins a banner naming the cause. A rejection means the key is revoked or unauthenticated, or the account is out of credit. Rate limiting SHALL produce a "busy, try again shortly" error and SHALL NOT change the license status.

#### Scenario: Revoked key
- **WHEN** a run fails because Anthropic reports the license key as invalid
- **THEN** the license status becomes "needs attention", the user sees "assistant temporarily unavailable", and admins see a banner saying the key was rejected

#### Scenario: Rate limited
- **WHEN** a run fails because the organisation's Anthropic account is rate limited
- **THEN** the user sees a retry-later error and the license status is unchanged

### Requirement: Per-user usage tracking
The system SHALL record, for every agent run, the user, the start and end time, the outcome, the input and output tokens, and the reported cost. Admins SHALL be able to view usage per user over a chosen period. A user SHALL be able to see their own usage.

#### Scenario: Usage report
- **WHEN** an admin opens the usage view for the last 30 days
- **THEN** they see each user's run count, token totals and cost, and can drill into a single user

### Requirement: Per-user quotas
Admins SHALL be able to set a platform default daily token quota and override it per user, where an empty value means unlimited. A user who has exhausted their quota SHALL be refused new runs until the next day (UTC) and told why.

#### Scenario: Quota exhausted
- **WHEN** a user whose consumption today has reached their daily quota sends a message
- **THEN** no run starts and the user sees that their daily limit is reached and when it resets
