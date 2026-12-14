"""Agent-generated files: storage, public download links, limits and expiry (design D3-D7).

A file's link is `{PUBLIC_BASE_URL}/files/{token}/{filename}`. The token is 256 random bits and only
its sha256 is stored, so the database alone gives no working links. Bytes live in DATA_DIR/files/{id}.
"""
import asyncio
import hashlib
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import clock
from ..config import Settings
from ..models import Conversation, GeneratedFile, User

log = logging.getLogger(__name__)

# Fixed extension -> media type map. Nothing is ever served as HTML.
MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "tsv": "text/tab-separated-values; charset=utf-8",
    "json": "application/json",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "md": "text/markdown; charset=utf-8",
    "txt": "text/plain; charset=utf-8",
    "ttl": "text/turtle; charset=utf-8",
    "nt": "application/n-triples",
    "jsonld": "application/ld+json",
    "rdf": "application/rdf+xml",
    "rq": "application/sparql-query",
    "sparql": "application/sparql-query",
}
MAX_NAME = 100
ORPHAN_GRACE_SECONDS = 600  # a file being written has no committed row yet


class FileRefused(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class StoredFile:
    row: GeneratedFile
    url: str


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def safe_filename(name: str) -> str:
    """Base name only, characters limited to [A-Za-z0-9._-], allowed extension, at most 100 characters."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base)
    stem, dot, ext = base.rpartition(".")
    ext = ext.lower() if dot else ""
    if ext not in MEDIA_TYPES:
        allowed = ", ".join(f".{e}" for e in MEDIA_TYPES)
        raise FileRefused(400, "unsupported_type", f"Unsupported file type. Allowed extensions: {allowed}.")
    stem = stem.strip("._-") or "file"
    return f"{stem[: MAX_NAME - len(ext) - 1]}.{ext}"


def files_dir(settings: Settings) -> Path:
    d = Path(settings.data_dir) / "files"
    d.mkdir(parents=True, exist_ok=True)
    return d


def file_url(settings: Settings, token: str, filename: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/files/{token}/{quote(filename)}"


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):g} MB"


def store_file(db: Session, settings: Settings, *, user_id: str, conversation_id: str | None,
               filename: str, data: bytes) -> StoredFile:
    user = db.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise FileRefused(403, "unknown_user", "Files can only be created for an active platform user.")
    name = safe_filename(filename)
    if not data:
        raise FileRefused(400, "empty_file", "The file is empty.")
    if len(data) > settings.file_max_bytes:
        raise FileRefused(413, "file_too_large",
                          f"The file is larger than the {_mb(settings.file_max_bytes)} limit. "
                          "Narrow the query or split the export into several files.")
    now = clock.now()
    count, total = db.execute(
        select(func.count(GeneratedFile.id), func.coalesce(func.sum(GeneratedFile.size_bytes), 0))
        .where(GeneratedFile.user_id == user_id, GeneratedFile.expires_at > now)
    ).one()
    if count >= settings.file_max_per_user:
        raise FileRefused(429, "file_quota",
                          f"This user already has {count} files (the limit is {settings.file_max_per_user}). "
                          f"Files are deleted {settings.file_retention_hours} hours after they are created.")
    if total + len(data) > settings.file_max_total_bytes_per_user:
        raise FileRefused(429, "file_quota",
                          f"This user's files would exceed {_mb(settings.file_max_total_bytes_per_user)} in total. "
                          f"Files are deleted {settings.file_retention_hours} hours after they are created.")
    if conversation_id:
        conv = db.get(Conversation, conversation_id)
        if conv is None or conv.owner_id != user_id:
            conversation_id = None

    token = secrets.token_urlsafe(32)
    row = GeneratedFile(token_hash=token_hash(token), user_id=user_id, conversation_id=conversation_id,
                        filename=name, media_type=MEDIA_TYPES[name.rsplit(".", 1)[1]], size_bytes=len(data),
                        created_at=now, expires_at=now + timedelta(hours=settings.file_retention_hours))
    db.add(row)
    db.flush()
    target = files_dir(settings) / row.id
    part = target.with_suffix(".part")
    part.write_bytes(data)
    os.replace(part, target)
    try:
        db.commit()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    log.info("file stored: id=%s user=%s size=%d type=%s", row.id, user_id, len(data), row.media_type)
    return StoredFile(row, file_url(settings, token, name))


def find_live(db: Session, settings: Settings, token: str) -> tuple[GeneratedFile, Path] | None:
    """The file for a link token, if it has not expired and its bytes exist."""
    if not token or len(token) > 100:
        return None
    row = db.scalar(select(GeneratedFile).where(GeneratedFile.token_hash == token_hash(token)))
    if row is None or row.expires_at <= clock.now():
        return None
    path = files_dir(settings) / row.id
    return (row, path) if path.is_file() else None


def cleanup(db: Session, settings: Settings, now: datetime | None = None) -> int:
    """Delete expired files (rows and bytes) and bytes whose row is gone. Returns how many were removed."""
    now = now or clock.now()
    d = files_dir(settings)
    expired = list(db.scalars(select(GeneratedFile.id).where(GeneratedFile.expires_at <= now)))
    if expired:
        db.execute(delete(GeneratedFile).where(GeneratedFile.id.in_(expired)))
        db.commit()
    removed = 0
    for fid in expired:
        (d / fid).unlink(missing_ok=True)
        removed += 1
    live = set(db.scalars(select(GeneratedFile.id)))
    cutoff = time.time() - ORPHAN_GRACE_SECONDS
    for path in d.iterdir():
        fid = path.name.removesuffix(".part")
        if fid not in live and path.is_file() and path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)  # deleted conversation or user, or an interrupted write
            removed += 1
    if removed:
        log.info("file cleanup removed %d file(s)", removed)
    return removed


def cleanup_once(settings: Settings) -> int:
    from ..db import session_scope

    with session_scope() as db:
        return cleanup(db, settings)


async def cleanup_loop(settings: Settings, interval: float) -> None:
    """Every `interval` seconds (the app also cleans up once at startup, before serving)."""
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(cleanup_once, settings)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("file cleanup failed")
