"""Validate a Claude subscription token with one minimal headless Claude Code turn.

An OAuth token cannot be checked with the token-free Models API call used for Console keys, so
validation runs the CLI once: no tools, no MCP servers, no settings, a one-word prompt, a scratch
config directory and a short timeout. It may use a handful of tokens from the owner's plan.
"""
import asyncio
import logging
import os
import tempfile
from collections.abc import Callable

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage

from ..config import Settings
from ..services.license import REJECTED, UNAVAILABLE, VALID, ValidationResult
from .options import foreign_auth_source, oauth_env
from .runs import AgentDriver, SdkDriver

log = logging.getLogger(__name__)

VALIDATION_TIMEOUT_SECONDS = 60.0
VALIDATION_PROMPT = "Reply with the single word OK."

_REJECTING_ERRORS = {"authentication_failed", "billing_error"}


def validation_options(settings: Settings, token: str, config_dir: str,
                       host_env: dict[str, str] | None = None) -> ClaudeAgentOptions:
    env = oauth_env(token, config_dir, dict(os.environ) if host_env is None else host_env)
    return ClaudeAgentOptions(
        model=settings.agent_model,
        system_prompt="You are a connectivity check.",
        tools=[],
        allowed_tools=[],
        permission_mode="dontAsk",
        mcp_servers={},
        strict_mcp_config=True,
        setting_sources=[],
        cwd=config_dir,
        env=env,
        max_turns=1,
    )


def classify(messages: list) -> ValidationResult:
    """Outcome of a validation turn from the messages it produced."""
    for msg in messages:
        source = foreign_auth_source(msg)
        if source:
            # Something other than the token would have authenticated: never accept that.
            return ValidationResult(UNAVAILABLE, f"The agent runtime used another credential ({source}).")
        if isinstance(msg, AssistantMessage) and msg.error:
            if str(msg.error) in _REJECTING_ERRORS:
                return ValidationResult(REJECTED, "Claude rejected the token.")
            if str(msg.error) == "rate_limit":
                return ValidationResult(VALID)  # authenticated; only throttled
    result = next((m for m in messages if isinstance(m, ResultMessage)), None)
    if result is None:
        return ValidationResult(UNAVAILABLE, "The check ended without a result.")
    if not result.is_error:
        return ValidationResult(VALID)
    status = result.api_error_status or 0
    if status in (401, 403):
        return ValidationResult(REJECTED, f"Claude rejected the token (HTTP {status}).")
    if status == 429:
        return ValidationResult(VALID)
    return ValidationResult(UNAVAILABLE, f"The check failed (HTTP {status})." if status else "The check failed.")


async def validate_subscription_token(
    token: str,
    *,
    settings: Settings,
    driver_factory: Callable[[ClaudeAgentOptions], AgentDriver] = SdkDriver,
    timeout: float = VALIDATION_TIMEOUT_SECONDS,
) -> ValidationResult:
    with tempfile.TemporaryDirectory(prefix="kgp-token-check-") as scratch:
        driver = driver_factory(validation_options(settings, token, scratch))
        messages: list = []
        try:
            async with asyncio.timeout(timeout):
                async for msg in driver.stream(VALIDATION_PROMPT):
                    messages.append(msg)
                    if foreign_auth_source(msg):
                        break  # init arrives before any API call: stop before another credential is used
        except TimeoutError:
            return ValidationResult(UNAVAILABLE, "The check timed out.")
        except Exception as exc:  # CLI could not start, connection failed, ...
            log.warning("token validation failed to run: %s", type(exc).__name__)
            return ValidationResult(UNAVAILABLE, "The check could not run.")
    return classify(messages)
