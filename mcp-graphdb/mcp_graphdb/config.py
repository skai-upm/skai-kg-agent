"""MCP server configuration. The shared MCP token is required."""
from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mcp_token: SecretStr
    backend_internal_url: str = "http://backend:8000"
    config_cache_ttl_seconds: float = 30.0
    row_limit: int = 500
    triple_limit: int = 2000
    query_timeout_seconds: float = 30.0
    # export_query: whole results go straight to a file, so the caps are much higher than row_limit
    export_row_limit: int = 100_000
    export_triple_limit: int = 500_000
    export_max_bytes: int = 25 * 1024 * 1024
    host: str = "0.0.0.0"
    port: int = 8080

    @field_validator("mcp_token")
    @classmethod
    def _long_enough(cls, v: SecretStr) -> SecretStr:
        if len(v.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
