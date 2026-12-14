"""Hands finished files to the backend, which stores them and issues the public download link.

This client only ever talks to the backend's internal API; it is separate from the GraphDB client
and its read-only request allowlist.
"""
import httpx

from .errors import KGToolError


class FileNotStored(KGToolError):
    pass


class FileStoreClient:
    def __init__(self, backend_url: str, token: str, *, transport: httpx.AsyncBaseTransport | None = None,
                 timeout: float = 60.0):
        self._url = backend_url.rstrip("/") + "/internal/files"
        self._token = token
        self._transport = transport
        self._timeout = timeout

    async def store(self, user: str, conversation: str | None, filename: str, data: bytes) -> dict:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "X-Platform-User": user,
            "X-File-Name": filename,
            "Content-Type": "application/octet-stream",
        }
        if conversation:
            headers["X-Platform-Conversation"] = conversation
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=self._timeout,
                                         follow_redirects=False) as c:
                r = await c.post(self._url, content=data, headers=headers)
        except httpx.HTTPError as exc:
            raise FileNotStored("The file could not be saved right now. Try again later.") from exc
        if r.status_code == 200:
            return r.json()
        try:
            message = r.json()["detail"]["message"]
        except (ValueError, KeyError, TypeError):
            message = "the file could not be saved"
        raise FileNotStored(f"File not created: {message}")
