"""ClaudeAgentOptions for one agent run (design D2)."""
import os
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, SystemMessage

from ..config import Settings
from ..services.agent_files import user_config_dir, user_work_dir
from .prompt import RepoInfo, build_system_prompt

MCP_SERVER = "kg"
KG_TOOL_NAMES = (
    "list_repositories",
    "sparql_query",
    "list_named_graphs",
    "schema_summary",
    "describe_resource",
    "search_labels",
    "export_query",  # writes a downloadable file, never the graph
    "create_file",
)
KG_TOOLS = [f"mcp__{MCP_SERVER}__{n}" for n in KG_TOOL_NAMES]

# The MCP config is passed to the CLI on its command line, so a literal token would be visible in
# the process arguments. The token goes in the subprocess env instead and the CLI expands it.
MCP_TOKEN_ENV = "KG_MCP_TOKEN"

# Platform secrets that must never reach the CLI subprocess.
_PLATFORM_SECRETS = {
    "DATABASE_URL",
    "SECRETS_ENCRYPTION_KEY",
    "SESSION_SECRET",
    "MCP_TOKEN",
    "BOOTSTRAP_ADMIN_EMAIL",
    "BOOTSTRAP_ADMIN_PASSWORD",
    "TEST_DATABASE_URL",
}
# Host credentials or routing that could replace the platform license.
_CREDENTIAL_PREFIXES = ("ANTHROPIC_", "CLAUDE_", "AWS_", "GOOGLE_", "AZURE_", "VERTEX_", "BEDROCK_")
# Always blanked, whether or not the host sets them: only the subscription token may authenticate,
# and only against the Anthropic API.
ALWAYS_BLANK = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_CUSTOM_HEADERS",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR",
    "AWS_BEARER_TOKEN_BEDROCK",
)
OAUTH_TOKEN_ENV = "CLAUDE_CODE_OAUTH_TOKEN"
# Files where the CLI could keep its own sign-in; per-user config dirs must not hold one.
STORED_CREDENTIAL_FILES = (".credentials.json",)


def scrubbed_env(host_env: dict[str, str]) -> dict[str, str]:
    """Blank out host variables the subprocess would otherwise inherit (the SDK merges os.environ).

    An empty value overrides the inherited one, so these never reach the agent process.
    """
    out: dict[str, str] = {}
    for key in host_env:
        upper = key.upper()
        if upper in _PLATFORM_SECRETS or upper.startswith(_CREDENTIAL_PREFIXES):
            out[key] = ""
    return out


def oauth_env(token: str, config_dir: str, host_env: dict[str, str]) -> dict[str, str]:
    """Child environment that can authenticate only with the subscription token."""
    env = scrubbed_env(host_env)
    env.update({k: "" for k in ALWAYS_BLANK})
    env.update(
        {
            OAUTH_TOKEN_ENV: token,
            "CLAUDE_CONFIG_DIR": config_dir,
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_TELEMETRY": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }
    )
    return env


def purge_stored_credentials(config_dir) -> None:
    """Remove any sign-in the CLI saved in a config dir, so only the env token can authenticate."""
    for name in STORED_CREDENTIAL_FILES:
        path = os.path.join(str(config_dir), name)
        if os.path.lexists(path):
            os.remove(path)


def foreign_auth_source(msg: Any) -> str | None:
    """The credential source named by an init message when it is not the OAuth token, else None.

    With CLAUDE_CODE_OAUTH_TOKEN the CLI reports apiKeySource "none"; any other value means an API
    key (env, helper or saved /login key) would be used instead.
    """
    if isinstance(msg, SystemMessage) and msg.subtype == "init" and isinstance(msg.data, dict):
        source = msg.data.get("apiKeySource")
        if source not in (None, "none"):
            return str(source)
    return None


def build_options(
    settings: Settings,
    *,
    user_id: str,
    oauth_token: str,
    repos: list[RepoInfo],
    resume: str | None = None,
    host_env: dict[str, str] | None = None,
    conversation_id: str | None = None,
) -> ClaudeAgentOptions:
    config_dir = user_config_dir(settings, user_id)
    purge_stored_credentials(config_dir)
    env = oauth_env(oauth_token, str(config_dir), dict(os.environ) if host_env is None else host_env)
    env[MCP_TOKEN_ENV] = settings.mcp_token.get_secret_value()
    return ClaudeAgentOptions(
        model=settings.agent_model,
        system_prompt=build_system_prompt(repos),
        tools=[],  # no built-in tools at all (Bash, Read, WebFetch, ...)
        allowed_tools=list(KG_TOOLS),
        permission_mode="dontAsk",  # anything not pre-approved is denied, never prompted for
        mcp_servers={
            MCP_SERVER: {
                "type": "http",
                "url": settings.mcp_url,
                "headers": {
                    "Authorization": f"Bearer ${{{MCP_TOKEN_ENV}}}",
                    "X-Platform-User": user_id,
                    # links generated files to the conversation, so deleting it deletes them
                    **({"X-Platform-Conversation": conversation_id} if conversation_id else {}),
                },
            }
        },
        strict_mcp_config=True,  # ignore any other MCP configuration
        setting_sources=[],  # no host CLAUDE.md, settings, skills or hooks
        cwd=str(user_work_dir(settings, user_id)),
        env=env,
        max_turns=settings.agent_max_turns,
        include_partial_messages=True,
        resume=resume,
    )
