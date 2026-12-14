"""Per-user agent directories: CLAUDE_CONFIG_DIR (session transcripts) and an empty working dir."""
import re
import shutil
from pathlib import Path

from ..config import Settings

_SAFE_ID = re.compile(r"^[A-Za-z0-9-]{1,100}$")


def user_root(settings: Settings, user_id: str) -> Path:
    if not _SAFE_ID.match(user_id):
        raise ValueError("invalid user id")
    return Path(settings.data_dir).resolve() / "users" / user_id


def user_config_dir(settings: Settings, user_id: str) -> Path:
    p = user_root(settings, user_id) / "claude"
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def user_work_dir(settings: Settings, user_id: str) -> Path:
    p = user_root(settings, user_id) / "work"
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def delete_session_files(settings: Settings, user_id: str, sdk_session_id: str | None) -> int:
    """Remove a session's transcript (<id>.jsonl) and its subagent dir. Returns files/dirs removed."""
    if not sdk_session_id or not _SAFE_ID.match(sdk_session_id):
        return 0
    projects = user_root(settings, user_id) / "claude" / "projects"
    if not projects.is_dir():
        return 0
    removed = 0
    for proj in projects.iterdir():
        f = proj / f"{sdk_session_id}.jsonl"
        if f.is_file():
            f.unlink()
            removed += 1
        d = proj / sdk_session_id
        if d.is_dir():
            shutil.rmtree(d)
            removed += 1
    return removed


def delete_user_files(settings: Settings, user_id: str) -> None:
    shutil.rmtree(user_root(settings, user_id), ignore_errors=True)


def session_file_exists(settings: Settings, user_id: str, sdk_session_id: str | None) -> bool:
    """Whether the SDK transcript for this session is still in the user's config dir."""
    if not sdk_session_id or not _SAFE_ID.match(sdk_session_id):
        return False
    projects = user_root(settings, user_id) / "claude" / "projects"
    return projects.is_dir() and any(p.is_file() for p in projects.glob(f"*/{sdk_session_id}.jsonl"))
