# Tasks

## 1. Fingerprint storage

- [x] 1.1 Add `Conversation.repos_fingerprint` and migration 0004 (add and drop with `batch_alter_table`). Verify with `pytest tests/test_migrations.py -k 0004` in `backend/` and `alembic check` (no drift).

## 2. Notice

- [x] 2.1 Add `repos_fingerprint` and `repository_change_notice` in `app/agent/prompt.py`. Prefix the notice in `runs.py` when there is history and the fingerprint differs, and store the fingerprint after output. Verify with `pytest tests/test_agent.py -k "repository_change or fingerprint or first_message"`.
- [x] 2.2 Do not store the fingerprint when the run ended on an SDK assistant error (found while applying: a rate-limited run swallowed the notice). Verify with `pytest tests/test_agent.py -k announcing`.

## 3. Integration check

- [x] 3.1 Run the full backend suite on SQLite and confirm that it passes.
