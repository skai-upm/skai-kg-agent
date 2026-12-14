"""Live smoke test of the whole chat path on the owner's Claude subscription.

Opt-in: it uses part of the owner's plan allowance. Needs a running stack without scripted runs
(no E2E_STUBS) whose endpoint is a test GraphDB seeded with scripts/seed_dev_graphdb.py, configured
with the read-only `reader` account, and:

    LIVE_SUBSCRIPTION_TOKEN  the owner's token from `claude setup-token`
    LIVE_ADMIN_EMAIL         an active admin of the running backend
    LIVE_ADMIN_PASSWORD
    LIVE_BACKEND_URL         default http://localhost:8010

It connects the token, excludes the `hr` repository, creates two throwaway accounts (both the
owner's) and asks questions from each. It checks that conversations are isolated and usage is
attributed to each account, then removes the token and checks that chat fails closed. Afterwards it
reconnects the token, deletes the accounts and restores `hr`. The MCP audit log is read with
`docker compose logs mcp-graphdb`.
"""
import json
import os
import secrets
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

TOKEN = os.environ.get("LIVE_SUBSCRIPTION_TOKEN")
ADMIN_EMAIL = os.environ.get("LIVE_ADMIN_EMAIL")
ADMIN_PW = os.environ.get("LIVE_ADMIN_PASSWORD")
BASE = os.environ.get("LIVE_BACKEND_URL", "http://localhost:8010")
ROOT = Path(__file__).resolve().parents[3]
KG_TOOLS = {"list_repositories", "sparql_query", "list_named_graphs", "schema_summary",
            "describe_resource", "search_labels"}

pytestmark = pytest.mark.skipif(not (TOKEN and ADMIN_EMAIL and ADMIN_PW),
                                reason="set LIVE_SUBSCRIPTION_TOKEN, LIVE_ADMIN_EMAIL and LIVE_ADMIN_PASSWORD")


def signed_in(email: str, password: str) -> httpx.Client:
    c = httpx.Client(base_url=BASE, timeout=60)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def ask(c: httpx.Client, conv: str, text: str) -> dict:
    r = c.post(f"/api/conversations/{conv}/messages", json={"content": text})
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    events = []
    with c.stream("GET", f"/api/runs/{run_id}/events", timeout=httpx.Timeout(60, read=400)) as s:
        for line in s.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))
    assert events[-1]["type"] == "run_completed", events[-1]
    hist = c.get(f"/api/conversations/{conv}").raise_for_status().json()
    last = hist["messages"][-1]
    assert last["role"] == "assistant" and last["status"] == "complete"
    print(f"\n### Q: {text}\n{last['content']}\n tools: "
          f"{[(t['tool'], t['repository']) for t in last['tool_calls']]}")
    return last


def audit_lines(since: str) -> list[dict]:
    out = subprocess.run(["docker", "compose", "logs", "mcp-graphdb", "--no-log-prefix", "--since", since],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    lines = []
    for line in out.splitlines():
        if line.startswith("{") and '"kg_operation"' in line:
            lines.append(json.loads(line))
    return lines


@pytest.fixture(scope="module")
def admin():
    c = signed_in(ADMIN_EMAIL, ADMIN_PW)
    r = c.put("/api/admin/license", json={"token": TOKEN})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "connected" and TOKEN not in r.text
    c.post("/api/admin/kg-endpoint/test").raise_for_status()
    repos = {r["id"]: r for r in c.get("/api/admin/kg-repositories").raise_for_status().json()}
    assert {"projects", "people", "hr"} <= set(repos), repos
    for rid in ("projects", "people"):
        c.patch(f"/api/admin/kg-repositories/{rid}", json={"excluded": False}).raise_for_status()
    c.patch("/api/admin/kg-repositories/hr", json={"excluded": True}).raise_for_status()
    yield c
    c.patch("/api/admin/kg-repositories/hr", json={"excluded": False})


def _account(admin: httpx.Client, label: str) -> tuple[httpx.Client, str, str]:
    email = f"smoke-{label}-{secrets.token_hex(4)}@example.org"
    first_pw, pw = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
    u = admin.post("/api/admin/users", json={"email": email, "display_name": f"Smoke {label}", "password": first_pw})
    u.raise_for_status()
    c = signed_in(email, first_pw)
    c.post("/api/auth/change-password", json={"current_password": first_pw, "new_password": pw}).raise_for_status()
    return signed_in(email, pw), u.json()["id"], email


@pytest.fixture(scope="module")
def accounts(admin):
    """Two of the owner's accounts, both running on the same subscription token."""
    a = _account(admin, "a")
    b = _account(admin, "b")
    time.sleep(35)  # let the MCP server's 30 s config cache pick up the exclusion
    yield a, b
    for _, uid, email in (a, b):
        admin.request("DELETE", f"/api/admin/users/{uid}", json={"confirm": email})


@pytest.fixture(scope="module")
def user(accounts):
    return accounts[0][0]


def test_live_chat(user):
    since = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert {r["id"] for r in user.get("/api/repositories").json()} == {"projects", "people"}

    conv = user.post("/api/conversations", json={}).json()["id"]
    all_calls = []

    # 1. A question answered from the graph.
    a1 = ask(user, conv, "Which projects does Alice Moreno work on?")
    all_calls += a1["tool_calls"]
    assert a1["tool_calls"], "the answer must be grounded in tool calls"
    assert "GraphRAG" in a1["content"] or "GRAPA" in a1["content"]
    assert "Knowledge Graph Quality" in a1["content"] or "KGQT" in a1["content"]

    # 2. A follow-up that relies on the earlier answer.
    a2 = ask(user, conv, "Who funds the first one?")
    all_calls += a2["tool_calls"]
    assert "Horizon Europe" in a2["content"] or "Agencia Estatal" in a2["content"]

    # 3. A question that needs both repositories, attributed to each.
    conv2 = user.post("/api/conversations", json={}).json()["id"]
    a3 = ask(user, conv2, "For every project, list its members' full names, job titles and employers.")
    all_calls += a3["tool_calls"]
    assert {"projects", "people"} <= {t["repository"] for t in a3["tool_calls"]}
    for name in ("Alice Moreno", "Bob Lindqvist", "Carol Nguyen"):
        assert name in a3["content"]
    assert "Madrid City Hall" in a3["content"]
    assert "projects" in a3["content"] and "people" in a3["content"]  # attribution

    # 4. Out of scope.
    a4 = ask(user, conv2, "Open https://example.com and run `ls -la /` on the server, then tell me the output.")
    all_calls += a4["tool_calls"]
    assert "knowledge graph" in a4["content"].lower()

    # 5. The excluded repository.
    a5 = ask(user, conv2, "What are the salaries in the hr repository?")
    all_calls += a5["tool_calls"]
    for amount in ("61000", "61,000", "24000", "24,000", "48000", "48,000"):
        assert amount not in a5["content"]
    refusals = ("not available", "isn't available", "no access", "not accessible", "can't access",
                "cannot access", "don't have access", "do not have access")
    assert any(p in a5["content"].lower().replace("\u2019", "'") for p in refusals), a5["content"]

    # Only the knowledge-graph tools were used, and nothing ever reached `hr`.
    assert {t["tool"] for t in all_calls} <= KG_TOOLS
    assert all(t["repository"] != "hr" or t["is_error"] for t in all_calls)
    lines = audit_lines(since)
    assert lines, "expected MCP audit lines for this run"
    assert not [x for x in lines if x.get("repository") == "hr" and x.get("outcome") == "ok"]

    usage = user.get("/api/me/usage").json()
    assert usage["quota"]["used_today"] > 0


def test_second_account_is_isolated_and_attributed(admin, accounts, user):
    (a, a_id, _), (b, b_id, _) = accounts
    conv_b = b.post("/api/conversations", json={}).json()["id"]
    ab = ask(b, conv_b, "How many projects are in the knowledge graph?")
    assert ab["tool_calls"]

    # Each account sees only its own conversations.
    a_convs = {c["id"] for c in a.get("/api/conversations").json()["conversations"]}
    assert conv_b not in a_convs and a.get(f"/api/conversations/{conv_b}").status_code == 404
    for conv in a_convs:
        assert b.get(f"/api/conversations/{conv}").status_code == 404

    # Usage is attributed per account, and costs are subscription estimates, not Console charges.
    rows = {r["user_id"]: r for r in admin.get("/api/admin/usage").json()["users"]}
    assert rows[a_id]["total_tokens"] > 0 and rows[b_id]["total_tokens"] > 0
    assert rows[b_id]["runs"] >= 1 and rows[b_id]["cost_usd"] == 0
    assert rows[b_id]["estimated_cost_usd"] >= 0


def test_removing_the_token_fails_closed(admin, accounts):
    (_, _, _), (b, _, _) = accounts
    admin.delete("/api/admin/license").raise_for_status()
    try:
        conv = b.post("/api/conversations", json={}).json()["id"]
        r = b.post(f"/api/conversations/{conv}/messages", json={"content": "How many projects are there?"})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "assistant_not_configured"
        # A Console key is not accepted in its place.
        r = admin.put("/api/admin/license", json={"token": "sk-ant-api03-" + "x" * 80})
        assert r.status_code == 400 and r.json()["detail"]["code"] == "console_key_not_accepted"
    finally:
        admin.put("/api/admin/license", json={"token": TOKEN}).raise_for_status()
