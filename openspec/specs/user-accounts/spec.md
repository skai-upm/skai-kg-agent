# user-accounts Specification

## Purpose
Lets people authenticate to the knowledge-graph platform with a login and password, and lets a superuser administer accounts. This keeps each person's conversations and agent runs tied to them and isolated from other users.

## Requirements

### Requirement: Roles
Every account SHALL have exactly one role: `user` or `admin` (superuser). Only admins SHALL be able to access the admin panel and the admin API. Both roles SHALL be able to use the chat.

#### Scenario: User calls the admin API
- **WHEN** a signed-in account with role `user` calls any admin operation
- **THEN** the system responds with 403 and performs no action

#### Scenario: Admin uses chat
- **WHEN** an admin opens the chat interface
- **THEN** they can converse with the agent like any user

### Requirement: Initial superuser bootstrap
On first start with no admin account, the system SHALL create one admin from operator-supplied bootstrap credentials and SHALL require that admin to change the password at first sign-in. With no bootstrap credentials and no admin, the system SHALL refuse to start.

#### Scenario: First start
- **WHEN** the platform starts with an empty account store and bootstrap credentials are configured
- **THEN** an admin account exists and its first sign-in forces a password change before any other action

#### Scenario: Existing admin
- **WHEN** the platform restarts and an admin already exists
- **THEN** no account is created or changed from the bootstrap credentials

### Requirement: Admin creates accounts
An admin SHALL be able to create accounts. Each new account has a unique login (email, case-insensitive), a display name, a role and an initial password. There SHALL be no self-service sign-up. A newly created account SHALL have to change its password at first sign-in.

#### Scenario: Create account
- **WHEN** an admin creates an account with an unused email, a name, role `user` and a valid initial password
- **THEN** the account exists, and its owner can sign in but must set a new password first

#### Scenario: Duplicate login rejected
- **WHEN** an admin creates an account whose email matches an existing one, ignoring case
- **THEN** the system rejects the request and no account is created

#### Scenario: No public sign-up
- **WHEN** an anonymous visitor attempts to register
- **THEN** no registration operation exists and no account is created

### Requirement: Admin modifies accounts
An admin SHALL be able to list and search accounts, and to change an account's email, display name and role. An admin SHALL be able to reset an account's password, which signs out all of that account's sessions and forces a password change at next sign-in.

#### Scenario: Change role
- **WHEN** an admin changes a `user` account to `admin`
- **THEN** that account can access the admin panel on its next request

#### Scenario: Reset password
- **WHEN** an admin resets a user's password
- **THEN** the user's existing sessions are invalidated and the next sign-in with the new password requires choosing a new one

### Requirement: Admin deactivates and deletes accounts
An admin SHALL be able to deactivate and reactivate an account. A deactivated account SHALL be unable to sign in, and its sessions and in-progress agent runs SHALL be terminated. An admin SHALL be able to delete an account permanently, which removes its conversations, messages and agent session data. Deletion SHALL require explicit confirmation.

#### Scenario: Deactivate
- **WHEN** an admin deactivates an account that has an active session and a running answer
- **THEN** the run is stopped, the session's next request yields 401, and sign-in is refused

#### Scenario: Delete
- **WHEN** an admin confirms deletion of an account
- **THEN** the account and all of its conversations are removed and cannot be retrieved through any API

### Requirement: Last admin protection
The system SHALL refuse any action that would leave no active admin. Such actions include deleting, deactivating or demoting the last active admin. An admin SHALL NOT be able to delete or deactivate their own account.

#### Scenario: Demote last admin
- **WHEN** the only active admin tries to change their own role to `user`
- **THEN** the system refuses with an explanation and the role is unchanged

### Requirement: Admin audit trail
Every admin action on accounts and platform settings SHALL be recorded with the acting admin, the target, the action and a timestamp. Passwords and secrets SHALL never be recorded. Admins SHALL be able to view this trail.

#### Scenario: Audit entry
- **WHEN** an admin deletes an account
- **THEN** the audit trail shows who deleted which account and when

### Requirement: Password policy and storage
The system SHALL require passwords of at least 12 characters and SHALL store only a salted, slow password hash. A plaintext password SHALL never be stored, logged or returned. A signed-in user SHALL be able to change their own password by providing the current one.

#### Scenario: Short password rejected
- **WHEN** a password shorter than 12 characters is set by an admin or a user
- **THEN** the system rejects it with a message stating the minimum length

#### Scenario: Password not recoverable from storage
- **WHEN** the stored account record is inspected
- **THEN** it contains a password hash and not the password

### Requirement: Sign in
The system SHALL authenticate a user with a login and password and, on success, establish a session carried in an HttpOnly, Secure, SameSite cookie. Failed attempts SHALL return a generic error that does not reveal whether the login exists.

#### Scenario: Successful sign in
- **WHEN** an active user submits a registered login and the correct password
- **THEN** a session is established and the user is taken to the chat interface, or to the password-change screen if a change is required

#### Scenario: Wrong credentials
- **WHEN** a user submits an unknown login or a wrong password
- **THEN** the system responds with the same generic "invalid login or password" error in both cases and does not establish a session

### Requirement: Brute-force protection
The system SHALL limit failed sign-in attempts per account and per client address. After 10 failures within 15 minutes, further attempts for that account or address SHALL be refused until the window passes.

#### Scenario: Too many failures
- **WHEN** 10 failed sign-in attempts for the same login occur within 15 minutes
- **THEN** the next attempt is refused with a "too many attempts" error, even if the password is correct

### Requirement: Authenticated access only
Every page and API operation other than sign-in and health checks SHALL require a valid session. Requests without one SHALL be rejected (API) or redirected to sign-in (pages).

#### Scenario: Anonymous API request
- **WHEN** a request without a valid session calls a chat or admin API
- **THEN** the system responds with 401 and performs no action

### Requirement: Session expiry and sign out
Sessions SHALL expire after 12 hours of inactivity, and in any case 7 days after sign-in. A user SHALL be able to sign out, which invalidates the session immediately on the server.

#### Scenario: Sign out
- **WHEN** a signed-in user signs out
- **THEN** the session is invalidated and reusing its cookie yields 401

#### Scenario: Idle expiry
- **WHEN** a session has been idle for more than 12 hours
- **THEN** the next request with it is treated as unauthenticated

### Requirement: Cross-site request protection
State-changing requests SHALL be protected against cross-site request forgery.

#### Scenario: Forged request
- **WHEN** a state-changing request arrives with a valid session cookie but without the expected CSRF token
- **THEN** the system rejects it with 403 and performs no action
