# anthropic-license Specification

## Purpose
Lets the platform owner connect their own Claude subscription, through a token created with `claude setup-token`, as the single credential that powers every account's agent runs. The platform is for personal use only. It keeps the token confidential, never falls back to a Console API key, and accounts for usage per account.

## Requirements

### Requirement: Guided license setup from the owner's Claude account
The admin panel SHALL provide a license setup flow that:
1. explains how to create a subscription token by running `claude setup-token` and signing in with the owner's Claude account;
2. states that the platform is for the personal use of the subscription holder only, and that a Console API key is required if anyone else will use it;
3. accepts the pasted token.

Users without the admin role SHALL have no access to this flow.

#### Scenario: Admin starts setup
- **WHEN** an admin opens the license settings while no license is connected
- **THEN** they see the `claude setup-token` instructions, the personal-use notice and a field to paste the token

#### Scenario: Non-admin access
- **WHEN** a `user` account requests the license settings or API
- **THEN** the system responds with 403

### Requirement: License validation before storage
Before storing a submitted token, the system SHALL verify it by running a minimal agent turn with no tools, authenticated only by that token. The system SHALL store only tokens that authenticate. A value that is not a subscription token, such as a Console API key, SHALL be rejected without being validated.

#### Scenario: Valid token
- **WHEN** the admin submits a subscription token that authenticates
- **THEN** it is stored as the platform license and the status shows "connected"

#### Scenario: Invalid or expired token
- **WHEN** the admin submits a token that fails authentication
- **THEN** nothing is stored and the admin sees that the token was rejected

#### Scenario: Console key submitted
- **WHEN** the admin submits a Console API key
- **THEN** nothing is stored and the admin is told that a subscription token from `claude setup-token` is required

#### Scenario: Service unreachable
- **WHEN** validation cannot reach Anthropic or times out
- **THEN** nothing is stored and the admin is told to retry

### Requirement: License confidentiality
The subscription token SHALL be encrypted at rest with a key held outside the database. It SHALL never be returned to any client after it is saved. It SHALL never appear in logs, error messages, audit events, transcripts or agent-visible content. The admin panel SHALL show only a masked form (last 4 characters), when it was connected and by whom. Moving to this mode SHALL remove any stored Console key material.

#### Scenario: Viewing license status
- **WHEN** an admin views the license settings
- **THEN** the response contains the status, the masked token, the connection date and the connecting admin, and does not contain the full token

#### Scenario: Database exposure
- **WHEN** the settings table is read without the encryption key
- **THEN** the token cannot be recovered from it

### Requirement: Single license powers all agent runs
Every agent run, from any platform account, SHALL authenticate only with the stored subscription token. Each user's sessions SHALL stay isolated. Users SHALL NOT be asked for, and SHALL NOT be able to supply, their own credentials. Runs SHALL NOT fall back to:
- Console API keys;
- host credentials or sign-in state;
- cloud providers;
- any other account.

When no token is connected, or the token needs attention, no run SHALL start. Users SHALL see that the service is not configured or unavailable, and admins SHALL additionally see a link to the license settings.

#### Scenario: No license connected
- **WHEN** a user sends a chat message while no token is connected
- **THEN** no run starts and the user sees "The assistant is not configured yet. Contact your administrator."

#### Scenario: Host has a Console key
- **WHEN** the stored token is unavailable and the host environment contains a valid Console API key
- **THEN** no run starts and the user sees that the assistant is unavailable

### Requirement: Replace and remove the license
An admin SHALL be able to replace the token, which goes through the same validation, or remove it. Removal SHALL delete the stored ciphertext. If a replacement fails validation, the current token SHALL stay in use. Runs already in progress SHALL finish on the token they started with. A run that started on an earlier token SHALL NOT change the status of a newer one.

#### Scenario: Replace token
- **WHEN** an admin replaces the license with a new valid token
- **THEN** subsequent runs use the new token and the masked value updates

#### Scenario: Stale run fails after replacement
- **WHEN** a run started on the previous token fails authentication after a new token was connected
- **THEN** the new token's status stays "connected"

### Requirement: License health monitoring
If the token is rejected during a run because it has expired or been revoked, the system SHALL:
- end that run;
- mark the license "needs attention";
- show users a generic "assistant temporarily unavailable" error;
- show admins a banner that says the token must be renewed with `claude setup-token`.

Rate limiting or reaching the subscription's usage limit SHALL produce a "busy, try again later" error, including the reset time when one is provided. It SHALL NOT change the license status.

#### Scenario: Revoked token
- **WHEN** a run fails because Anthropic rejects the subscription token
- **THEN** the license status becomes "needs attention", the user sees "assistant temporarily unavailable", and admins see a banner asking them to renew the token

#### Scenario: Subscription usage limit reached
- **WHEN** a run fails because the subscription's usage limit has been reached
- **THEN** the user sees a retry-later error with the reset time when provided, and the license status is unchanged

### Requirement: Per-user usage tracking
The system SHALL record, for every agent run, the user, the start and end time, the outcome, the input and output tokens, and the reported cost. The reported cost SHALL be labelled as an estimate when it comes from a subscription run. Historical Console costs SHALL be preserved and labelled as such. Admins SHALL be able to view usage per user over a chosen period. A user SHALL be able to see their own usage.

#### Scenario: Usage report
- **WHEN** an admin opens the usage view for the last 30 days
- **THEN** they see each user's run count and token totals, with cost marked as estimated for subscription runs, and can drill into a single user

### Requirement: Per-user quotas
Admins SHALL be able to set a platform default daily token quota and override it per user, where an empty value means unlimited. A user who has exhausted their quota SHALL be refused new runs until the next day (UTC) and told why.

#### Scenario: Quota exhausted
- **WHEN** a user whose consumption today has reached their daily quota sends a message
- **THEN** no run starts and the user sees that their daily limit is reached and when it resets
