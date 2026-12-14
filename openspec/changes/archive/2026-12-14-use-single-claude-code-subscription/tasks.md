# Tasks

## 1. Token storage and validation

- [x] 1.1 Replace Console key handling in the license service with the subscription token:
  - format check (reject Console API keys);
  - encrypted storage;
  - masked status;
  - credential generation counter.

  Add an Alembic migration that clears stored Console key material, keeps usage rows and resets status to `not_configured`. Test non-admin access, redaction in responses and logs, and an idempotent migration.
- [x] 1.2 Implement token validation as a minimal headless Claude Code turn (no tools, no MCP, scratch config dir, short timeout), injectable for tests. Test acceptance, rejection, timeout and unreachable outcomes, and that nothing is stored on failure.

## 2. Agent runtime

- [x] 2.1 Update `build_options` to pass only `CLAUDE_CODE_OAUTH_TOKEN`, and blank these variables in the child environment:
  - API keys and auth tokens;
  - base URL;
  - Bedrock, Vertex and Foundry switches;
  - cloud credentials.

  Ensure per-user config dirs hold no OAuth state. Abort the run if the init message reports an auth source other than the token. Test the case where the host has a Console key or foreign sign-in state, and check that resume, conversation deletion and MCP access stay user-scoped.
- [x] 2.2 Map errors for subscription runs:
  - authentication failure → `needs_attention`, via a generation-fenced status write;
  - plan usage limit or rate limit → `assistant_busy` with the reset time, license status unchanged.

  Test a stale run after replacement, a rejected replacement keeping the current token, revocation, and limit exhaustion.

## 3. UI, docs and verification

- [x] 3.1 Replace the Console form on the admin license page with:
  - the `claude setup-token` instructions;
  - the personal-use notice;
  - the paste-and-validate field and the renew banner.

  Add the personal-use notice to the user-creation page. Label subscription costs as estimates in the usage views. Component tests for each status and for the full token never being rendered.
- [x] 3.2 Update the root and backend READMEs:
  - token creation and renewal;
  - the personal-use condition;
  - migration from a Console key;
  - rollback.

  Update the E2E stubs and fixtures to the token format.
- [x] 3.3 Live smoke test with the owner's token, after the owner's approval, since it uses plan allowance:
  - two of the owner's platform accounts each run questions, with isolated conversations and separate token attribution;
  - only kg tools are used, and the excluded repository is never queried;
  - revoking or removing the token makes chat fail closed, with no Console fallback.

  This also covers the live checks deferred from base tasks 7.7 and 7.8.

  Done on 2026-12-14 in a throwaway stack (own Postgres, seeded dev GraphDB, real SDK), with the owner's approval. The token was copied from the dev stack's encrypted store without being displayed, and the dev stack was not modified.
  - `tests/integration/test_agent_live.py`: 3/3 passed.
  - The excluded-repository check now also accepts "can't access" phrasing, after the agent refused correctly with words the test did not list.
