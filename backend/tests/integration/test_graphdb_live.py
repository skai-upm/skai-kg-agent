"""Against a seeded test GraphDB (scripts/seed_dev_graphdb.py), for example the end-to-end stack's
(`KEEP_STACK=1 scripts/e2e.sh`, then seed it fully with `--url http://localhost:7210`; see the root README).

    GRAPHDB_URL=http://localhost:7210 pytest tests/integration
"""
import os

import pytest

from app.services import kg_endpoint as kg

URL = os.environ.get("GRAPHDB_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set GRAPHDB_URL to run against a seeded test GraphDB")
READER = ("reader", os.environ.get("DEV_GRAPHDB_READER_PASSWORD", "reader-dev-password"))
WRITER = ("writer", os.environ.get("DEV_GRAPHDB_WRITER_PASSWORD", "writer-dev-password"))
SEEDED = {"projects", "people", "hr"}  # scripts/seed_dev_graphdb.py grants the reader every repository
ADMIN = ("admin", os.environ.get("DEV_GRAPHDB_ADMIN_PASSWORD", "root"))


def test_reader_is_read_only():
    t = kg.probe_endpoint(URL, *READER)
    assert t.outcome == kg.OK
    assert {r.id for r in t.repositories if r.readable} == SEEDED
    assert t.writable_repos == []


def test_anonymous_rejected_once_security_is_on():
    assert kg.probe_endpoint(URL, None, None).outcome == kg.AUTH_FAILED


@pytest.mark.parametrize("creds", [WRITER, ADMIN], ids=["writer", "admin"])
def test_saving_write_capable_account_is_refused(admin_client, creds):
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": URL, "username": creds[0], "password": creds[1]})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "write_access_refused"
    assert admin_client.get("/api/admin/kg-endpoint").json()["configured"] is False


def test_saving_reader_succeeds(admin_client):
    r = admin_client.put("/api/admin/kg-endpoint", json={"base_url": URL, "username": READER[0], "password": READER[1]})
    assert r.status_code == 200, r.text
    assert {x["id"] for x in r.json()["repositories"] if x["available"]} == SEEDED


def test_writer_saved_only_with_explicit_acceptance(admin_client):
    body = {"base_url": URL, "username": WRITER[0], "password": WRITER[1], "accept_write_access": True}
    r = admin_client.put("/api/admin/kg-endpoint", json=body)
    assert r.status_code == 200, r.text
    wa = r.json()["write_access"]
    assert wa["accepted_by"] and set(wa["repositories"]) == SEEDED
