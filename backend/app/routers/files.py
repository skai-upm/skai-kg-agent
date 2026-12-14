"""Agent-generated files: internal upload (mcp-graphdb) and public, temporary download links."""
import hmac
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import api_error
from ..services import files as fs

router = APIRouter(tags=["files"])

USER_HEADER = "x-platform-user"
CONVERSATION_HEADER = "x-platform-conversation"
NAME_HEADER = "x-file-name"

# A download is never rendered by the browser: forced attachment, no sniffing, sandboxed, no referrer.
DOWNLOAD_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "Cache-Control": "private, no-store",
}
NOT_FOUND = {"detail": {"code": "not_found", "message": "This file does not exist or its link has expired."}}


def _check_internal(request: Request) -> None:
    expected = request.app.state.settings.mcp_token.get_secret_value()
    sent = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not sent or not hmac.compare_digest(sent, expected):
        raise api_error(401, "unauthorized", "Invalid internal token.")


@router.post("/internal/files", include_in_schema=False)
async def upload(request: Request, db: Session = Depends(get_db)):
    """Store a file for the user named in X-Platform-User; the body is the raw file content."""
    _check_internal(request)
    settings = request.app.state.settings
    limit = settings.file_max_bytes
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise api_error(413, "file_too_large", f"The file is larger than the {limit / 1048576:g} MB limit. "
                        "Narrow the query or split the export into several files.")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise api_error(413, "file_too_large", f"The file is larger than the {limit / 1048576:g} MB limit. "
                            "Narrow the query or split the export into several files.")
    try:
        stored = await run_in_threadpool(
            fs.store_file, db, settings,
            user_id=request.headers.get(USER_HEADER, ""),
            conversation_id=request.headers.get(CONVERSATION_HEADER) or None,
            filename=request.headers.get(NAME_HEADER, ""),
            data=bytes(body),
        )
    except fs.FileRefused as exc:
        raise api_error(exc.status, exc.code, exc.message) from exc
    row = stored.row
    return {"url": stored.url, "filename": row.filename, "media_type": row.media_type,
            "size_bytes": row.size_bytes, "expires_at": row.expires_at.isoformat()}


@router.get("/files/{token}/{filename}", include_in_schema=False)
def download(token: str, filename: str, request: Request, db: Session = Depends(get_db)):
    """Public: anyone with the link can download until it expires. No session is needed."""
    found = fs.find_live(db, request.app.state.settings, token)
    if found is None:
        return JSONResponse(NOT_FOUND, status_code=404, headers=DOWNLOAD_HEADERS)
    row, path = found
    disposition = f"attachment; filename=\"{row.filename}\"; filename*=UTF-8''{quote(row.filename)}"
    return FileResponse(path, media_type=row.media_type,
                        headers={**DOWNLOAD_HEADERS, "Content-Disposition": disposition})
