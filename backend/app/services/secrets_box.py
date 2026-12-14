"""Encryption of stored secrets (license key, GraphDB password) and log redaction."""
import logging
import re

from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings


class SecretsBox:
    """Fernet encryption with the master key from SECRETS_ENCRYPTION_KEY (never stored in the DB)."""

    def __init__(self, settings: Settings):
        self._f = Fernet(settings.secrets_encryption_key.get_secret_value().encode())

    def encrypt(self, plaintext: str) -> str:
        return self._f.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._f.decrypt(ciphertext.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("stored secret cannot be decrypted with the configured key") from exc


_ANTHROPIC_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]{4,}")


def redact(text: str) -> str:
    return _ANTHROPIC_KEY.sub("sk-ant-[REDACTED]", text)


class RedactingFilter(logging.Filter):
    """Masks Anthropic API keys in every log record (message and arguments)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        red = redact(msg)
        if red != msg:
            record.msg, record.args = red, None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


def install_log_redaction() -> None:
    f = RedactingFilter()
    root = logging.getLogger()
    for h in root.handlers:
        if not any(isinstance(x, RedactingFilter) for x in h.filters):
            h.addFilter(f)
    # Also catch records from loggers whose handlers are added later (e.g. uvicorn).
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "app"):
        lg = logging.getLogger(name)
        if not any(isinstance(x, RedactingFilter) for x in lg.filters):
            lg.addFilter(f)
