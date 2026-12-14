import pytest
from pydantic import ValidationError

from mcp_graphdb.config import Settings


def test_missing_token_fails_fast(monkeypatch):
    monkeypatch.delenv("MCP_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_valid(monkeypatch):
    monkeypatch.setenv("MCP_TOKEN", "t" * 40)
    assert Settings(_env_file=None).row_limit == 500
