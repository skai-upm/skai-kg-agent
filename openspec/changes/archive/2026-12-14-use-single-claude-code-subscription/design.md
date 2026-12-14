# Design

## Context

The base change stores one Console API key, encrypted with Fernet. It validates the key with a zero-token Models API call and passes it to the Claude Code subprocess as `ANTHROPIC_API_KEY`. The launcher blanks inherited `ANTHROPIC_*`/`CLAUDE_*` and cloud-provider variables, but the SDK merges the host environment. This change keeps that structure and swaps what is stored and how it reaches the runtime.

## Decisions

### Credential type and setup
- The license is a subscription OAuth token. The owner creates it locally with `claude setup-token` and pastes it into the admin license page.
- The page shows:
  - the setup command;
  - a personal-use notice: only the subscription holder may use this platform;
  - a paste field.
- The existing browser submission path is kept, along with its CSRF and admin-only checks.
- A token stored as a Console key, or a Console key submitted as a token, is rejected based on its format prefix, before validation.

### Storage and confidentiality
- The token is stored like the current key:
  - encrypted at rest with the master key;
  - never returned after saving;
  - shown only masked (last 4 characters), with the connection date and the admin who connected it.
- It never appears in logs, errors, audit events, transcripts or agent prompts.
- Migration removes any stored Console key material and keeps usage history and conversations.

### Validation
- An OAuth token can't be validated with the Models API call, which requires an API key.
- Validation instead runs a minimal headless Claude Code turn: no tools, no MCP, a one-token prompt and a short timeout. The run executes in a scratch config directory with the candidate token.
- Outcomes:
  - success: the token is stored;
  - authentication failure: rejected, nothing is stored;
  - network or timeout: the admin is told to retry, nothing is stored.
- Validation may consume a handful of tokens from the plan. The page says so.

### Runtime authentication
- `build_options` sets `CLAUDE_CODE_OAUTH_TOKEN` to the decrypted token. It explicitly blanks:
  - `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN`;
  - `ANTHROPIC_BASE_URL`;
  - `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX` and `CLAUDE_CODE_USE_FOUNDRY`;
  - the cloud credential variables.
- Per-user `CLAUDE_CONFIG_DIR` stays. It must contain no stored OAuth credentials, so the host's or another account's sign-in state cannot be picked up. The SDK init message's reported auth source is checked; if it is not the OAuth token, the run aborts as `assistant_unavailable`.
- The MCP allowlist, `tools=[]`, `strict_mcp_config` and the read-only GraphDB account are unchanged.

### Errors and health
- Authentication failure (an expired or revoked token) → license `needs_attention`, user sees "assistant temporarily unavailable", admin banner.
- Plan usage limit or rate limit → `assistant_busy`, with the reset time when the error provides it. The license status stays unchanged.
- Status writes carry the credential generation, so a run started on an old token can't mark a replacement unhealthy.

### Usage
- Per-user token totals and quotas are unchanged. The application quota is independent of the plan's limits.
- SDK `total_cost_usd` is stored, and the UI labels it "estimated (subscription)".
- Historical Console costs are preserved and labelled as such.

## Risks / Trade-offs

- [The token lasts about a year and may be revoked earlier] → The admin banner and a documented `claude setup-token` renewal path.
- [Plan limits are shared with the owner's other Claude use] → A clear busy state with reset time, and the per-user quotas.
- [Someone other than the owner is given access] → The personal-use notice on the license and user-creation pages, and the deployment docs. Going back to a Console key remains possible.
- [The validation turn costs a few tokens] → It runs only when a token is connected or replaced.

## Migration

1. Drain active runs.
2. Run the Alembic migration that clears the Console key and resets the license to `not_configured`. Usage rows are kept.
3. The admin pastes the subscription token.

Rollback: restore the base build and reconnect a Console key.
