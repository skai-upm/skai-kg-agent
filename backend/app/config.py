"""Backend configuration. Secrets are required: the app refuses to start without them."""
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- required secrets / infrastructure ---
    database_url: str
    secrets_encryption_key: SecretStr
    session_secret: SecretStr
    mcp_token: SecretStr

    # --- superuser bootstrap (used only when no admin exists) ---
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: SecretStr | None = None

    # --- agent ---
    agent_model: str = "claude-opus-5-5"
    agent_max_turns: int = 15
    max_concurrent_runs: int = 8
    run_timeout_seconds: int = 300
    mcp_url: str = "http://mcp-graphdb:8080/mcp"
    data_dir: Path = Path("./data")  # per-user CLAUDE_CONFIG_DIR / cwd roots live here

    # --- web ---
    cookie_secure: bool = True
    session_idle_hours: int = 12
    session_absolute_days: int = 7
    kg_resync_interval_seconds: int = 300
    static_dir: Path | None = Field(default=None)

    # --- agent-generated files (public, temporary download links) ---
    public_base_url: str = "http://localhost:8000"  # how users reach this server; prefixes download links
    file_retention_hours: int = 48
    file_max_bytes: int = 25 * 1024 * 1024
    file_max_per_user: int = 100
    file_max_total_bytes_per_user: int = 500 * 1024 * 1024
    file_cleanup_interval_seconds: int = 900

    # --- testing only: scripted agent runs and license validation (Playwright suite) ---
    e2e_stubs: bool = False

    @field_validator("secrets_encryption_key")
    @classmethod
    def _valid_fernet_key(cls, v: SecretStr) -> SecretStr:
        try:
            Fernet(v.get_secret_value().encode())
        except Exception as exc:  # noqa: BLE001
            raise ValueError("SECRETS_ENCRYPTION_KEY must be a urlsafe base64 32-byte Fernet key") from exc
        return v

    @field_validator("session_secret", "mcp_token")
    @classmethod
    def _long_enough(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
