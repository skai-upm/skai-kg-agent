"""Seed a *test* GraphDB with sample data and accounts: the end-to-end stack's (scripts/e2e.sh runs this
with --only projects,people) or any throwaway GraphDB used for the live integration tests. Never a real one.

Creates repositories `projects`, `people` and `hr`, loads dev-data/*.ttl, creates a read-only user and a
write-capable user, then enables GraphDB security. Idempotent: re-running skips what already exists.

    python scripts/seed_dev_graphdb.py [--url http://localhost:7200] [--only projects,people]

Dev-only credentials (override with env vars):
    reader / DEV_GRAPHDB_READER_PASSWORD (default "reader-dev-password")  -> read-only, use this in the platform
    writer / DEV_GRAPHDB_WRITER_PASSWORD (default "writer-dev-password")  -> can write; the platform must refuse it
    admin  / DEV_GRAPHDB_ADMIN_PASSWORD  (default "root", GraphDB's built-in admin)
"""
import argparse
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
REPOS = {
    "projects": ("Research projects", ROOT / "dev-data" / "projects.ttl"),
    "people": ("People and organisations", ROOT / "dev-data" / "people.ttl"),
    "hr": ("HR salaries (sample sensitive data)", ROOT / "dev-data" / "hr.ttl"),
}
READER_PW = os.environ.get("DEV_GRAPHDB_READER_PASSWORD", "reader-dev-password")
WRITER_PW = os.environ.get("DEV_GRAPHDB_WRITER_PASSWORD", "writer-dev-password")
ADMIN_PW = os.environ.get("DEV_GRAPHDB_ADMIN_PASSWORD", "root")


def repo_config(repo_id: str, title: str) -> str:
    return f"""
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .
[] a rep:Repository ;
   rep:repositoryID "{repo_id}" ;
   rdfs:label "{title}" ;
   rep:repositoryImpl [
     rep:repositoryType "graphdb:SailRepository" ;
     sr:sailImpl [ sail:sailType "graphdb:Sail" ; graphdb:ruleset "empty" ]
   ] .
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:7200")
    ap.add_argument("--only", help="comma-separated subset of repositories to create (default: all)")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    repos = {k: v for k, v in REPOS.items() if not args.only or k in args.only.split(",")}

    for _ in range(60):
        try:
            if httpx.get(f"{base}/rest/info/version", timeout=5).status_code in (200, 401):
                break
        except httpx.HTTPError:
            pass
        time.sleep(2)
    else:
        print("GraphDB is not reachable at", base, file=sys.stderr)
        return 1

    # If security is already on, act as the built-in admin.
    admin = httpx.Client(base_url=base, timeout=60)
    if admin.get("/rest/repositories").status_code == 401:
        admin = httpx.Client(base_url=base, timeout=60, auth=("admin", ADMIN_PW))

    existing = {r["id"] for r in admin.get("/rest/repositories").raise_for_status().json()}
    for rid, (title, ttl) in repos.items():
        if rid not in existing:
            r = admin.post("/rest/repositories",
                           files={"config": ("config.ttl", repo_config(rid, title), "text/turtle")})
            r.raise_for_status()
            print(f"created repository {rid}")
        count = int(admin.get(f"/repositories/{rid}/size").raise_for_status().text)
        if count == 0:
            admin.post(f"/repositories/{rid}/statements", content=ttl.read_bytes(),
                       headers={"Content-Type": "text/turtle"}).raise_for_status()
            print(f"loaded {ttl.name} into {rid}")

    users = {
        "reader": (READER_PW, ["ROLE_USER"] + [f"READ_REPO_{r}" for r in repos]),
        "writer": (WRITER_PW, ["ROLE_USER"] + [f"READ_REPO_{r}" for r in repos] + [f"WRITE_REPO_{r}" for r in repos]),
    }
    for name, (pw, authorities) in users.items():
        if admin.get(f"/rest/security/users/{name}").status_code == 200:
            # Keep grants in step with REPOS (for example after a repository is added).
            admin.put(f"/rest/security/users/{name}",
                      json={"password": pw, "grantedAuthorities": authorities}).raise_for_status()
            continue
        admin.post(f"/rest/security/users/{name}",
                   json={"password": pw, "grantedAuthorities": authorities}).raise_for_status()
        print(f"created GraphDB user {name}")

    if admin.get("/rest/security").json() is not True:
        admin.post("/rest/security", json=True).raise_for_status()
        print("enabled GraphDB security")
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
