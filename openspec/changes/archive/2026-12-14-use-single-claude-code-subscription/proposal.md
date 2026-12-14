# Use the owner's Claude subscription

## Why

GraphRAG is a personal tool. Every platform account belongs to one person, who also holds a Claude subscription. Currently every agent run uses a Claude Console API key stored in platform settings, which bills per use through a separate account. The owner wants the hosted agent to run on their own Claude subscription instead, as Claude Code does when they sign in locally.

## What Changes

- **Owner's subscription token.** The owner obtains a long-lived token by running `claude setup-token` and signing in with their Claude account. They paste the token into the admin license page, in place of the Console API key. Every agent run, from any of the owner's platform accounts, uses this token.
- **Personal-use condition.** Anthropic allows a Claude subscription to be used only by its holder. Only the owner may use the platform while it runs on the subscription token. The license page states this condition. If anyone else is ever given access, the platform must go back to a Console API key.
- **Fail closed.** Only the subscription token may reach the agent. Console keys, host credentials and cloud providers are removed from the agent's environment. Without a working token, no run starts.
- **Health and limits.**
  - An expired or revoked token marks the license as needing attention.
  - Reaching the plan's usage limit shows a retry message with the reset time, when it is known, and leaves the license status unchanged.
- **Unchanged.**
  - Platform user accounts, per-user chat isolation, token quotas and usage attribution.
  - The read-only GraphDB MCP boundary.
  - SDK-reported costs are kept, labelled as estimates.

## Capabilities

### Modified Capabilities

- `anthropic-license`: the license becomes the owner's subscription token. This covers guided setup, validation, confidentiality, run admission, replacement, health and usage for that token.

## Impact

- **Code affected:** the backend license service, admin API, agent launcher, persistence and migration; the frontend license and usage views; tests and fixtures; deployment docs.
- **Dependency on the base change:** depends on `add-kg-agent-chat-platform`. This requirement delta applies after that change's base specs are synced or archived. Its Console setup describes the current implementation.
- **Usage condition:** personal use by the subscription holder only. Usage counts against the owner's plan limits, which are shared with their other Claude use.
