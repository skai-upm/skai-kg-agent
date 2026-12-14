"""A tiny fake of GraphDB's repository-listing and security REST endpoints for tests."""
import base64

import httpx


class FakeGraphDB:
    def __init__(self, users: dict[str, tuple[str, dict[str, bool]]] | None = None, repos=("projects", "people")):
        # users: username -> (password, {repo_id: writable})
        self.repos = list(repos)
        self.users = users or {
            "reader": ("reader-pass", {r: False for r in self.repos}),
            "admin": ("admin-pass", {r: True for r in self.repos}),
        }
        self.mode = "ok"  # ok | down | html
        self.security_enabled = True
        self.authorities_endpoint = True  # False -> /rest/security/authenticated-user unavailable
        self.requests: list[httpx.Request] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if self.mode == "down":
            raise httpx.ConnectError("refused", request=req)
        if self.mode == "html":
            return httpx.Response(200, text="<html>hello</html>", headers={"content-type": "text/html"})
        if req.url.path == "/rest/security":
            return httpx.Response(200, text="true" if self.security_enabled else "false")
        auth = req.headers.get("authorization")
        if not self.security_enabled:
            perms = {r: True for r in self.repos}
        else:
            if not auth:
                return httpx.Response(401)
            user, _, pw = base64.b64decode(auth.split()[1]).decode().partition(":")
            if user not in self.users or self.users[user][0] != pw:
                return httpx.Response(401)
            perms = self.users[user][1]
        if req.url.path == "/rest/security/authenticated-user":
            if not self.authorities_endpoint:
                return httpx.Response(404)
            auths = ["ROLE_USER"] + [f"READ_REPO_{r}" for r in perms] + [f"WRITE_REPO_{r}" for r, w in perms.items() if w]
            return httpx.Response(200, json={"username": "x", "authorities": auths})
        if req.url.path != "/rest/repositories":
            return httpx.Response(404)
        # Like real GraphDB: `writable` describes the repository, not the account (always true here).
        return httpx.Response(200, json=[
            {"id": r, "title": f"{r} title", "uri": f"http://g/repositories/{r}", "type": "graphdb",
             "readable": r in perms, "writable": True, "local": True, "state": "RUNNING"}
            for r in self.repos
        ])
