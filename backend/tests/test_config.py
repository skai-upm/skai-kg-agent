import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings

BASE = {
    "DATABASE_URL": "sqlite://",
    "SESSION_SECRET": "s" * 40,
    "MCP_TOKEN": "m" * 40,
}


def _env(monkeypatch, **values):
    for k in ["DATABASE_URL", "SESSION_SECRET", "MCP_TOKEN", "SECRETS_ENCRYPTION_KEY"]:
        monkeypatch.delenv(k, raising=False)
    for k, v in values.items():
        monkeypatch.setenv(k, v)


def test_missing_encryption_key_fails_fast(monkeypatch):
    _env(monkeypatch, **BASE)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    assert "secrets_encryption_key" in str(exc.value)


def test_invalid_encryption_key_rejected(monkeypatch):
    _env(monkeypatch, **BASE, SECRETS_ENCRYPTION_KEY="not-a-key")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_short_mcp_token_rejected(monkeypatch):
    _env(monkeypatch, **{**BASE, "MCP_TOKEN": "short"}, SECRETS_ENCRYPTION_KEY=Fernet.generate_key().decode())
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_valid_settings(monkeypatch):
    _env(monkeypatch, **BASE, SECRETS_ENCRYPTION_KEY=Fernet.generate_key().decode())
    s = Settings(_env_file=None)
    assert s.agent_model == "claude-opus-5-5"
