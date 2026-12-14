"""Agent-generated files: internal upload, public temporary links, limits, expiry and cleanup."""
import os
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Conversation, GeneratedFile, User
from app.services import files as fs

from .conftest import make_user

TOKEN = "m" * 40


def upload(client, user_id, name="kpis.csv", data=b"a,b\n1,2\n", conversation=None, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}", "X-Platform-User": user_id, "X-File-Name": name}
    if conversation:
        headers["X-Platform-Conversation"] = conversation
    return client.post("/internal/files", content=data, headers=headers)


def link_path(url: str) -> str:
    return url.removeprefix("http://localhost:8000")


@pytest.fixture
def user(db):
    return make_user(db, email="owner@example.org")


@pytest.fixture
def anon(app):
    with TestClient(app) as c:  # no session cookie at all
        yield c


def test_upload_needs_the_internal_token(client, user):
    assert upload(client, user.id, token="x" * 40).status_code == 401
    r = client.post("/internal/files", content=b"x", headers={"X-Platform-User": user.id, "X-File-Name": "a.txt"})
    assert r.status_code == 401


def test_upload_and_public_download(client, anon, user, db, settings):
    r = upload(client, user.id, data=b"kpi,value\nK1,3\n")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["filename"] == "kpis.csv" and body["size_bytes"] == 15
    assert body["url"].startswith("http://localhost:8000/files/") and body["url"].endswith("/kpis.csv")
    token = body["url"].split("/")[-2]
    assert len(token) >= 43  # 256 bits
    row = db.scalar(select(GeneratedFile))
    assert row.token_hash == fs.token_hash(token) and token not in row.token_hash  # only the hash is stored

    d = anon.get(link_path(body["url"]))
    assert d.status_code == 200 and d.content == b"kpi,value\nK1,3\n"
    assert d.headers["content-type"].startswith("text/csv")
    assert d.headers["content-disposition"].startswith('attachment; filename="kpis.csv"')
    assert d.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in d.headers["content-security-policy"]
    assert d.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in d.headers["x-robots-tag"]
    assert d.headers["cache-control"] == "private, no-store"


def test_lookup_is_by_token_only(client, anon, user):
    url = upload(client, user.id).json()["url"]
    token = url.split("/")[-2]
    assert anon.get(f"/files/{token}/whatever.csv").status_code == 200


@pytest.mark.parametrize("path", ["/files/" + "A" * 43 + "/kpis.csv", "/files/short/x.csv", "/files/x"])
def test_unknown_links_are_404(anon, path):
    r = anon.get(path)
    assert r.status_code == 404


@pytest.mark.parametrize("name,expected", [
    ("../../etc/passwd.txt", "passwd.txt"),
    ("C:\\Users\\me\\report.MD", "report.md"),
    ("informe KPIs 2026 (final).xlsx", "informe_KPIs_2026_final.xlsx"),
    ("ñandú.csv", "and.csv"),
    (".csv", "file.csv"),
    ("x" * 300 + ".json", "x" * 95 + ".json"),
])
def test_filenames_are_sanitised(name, expected):
    assert fs.safe_filename(name) == expected


@pytest.mark.parametrize("name", ["page.html", "script.js", "image.svg", "noext", "a.exe", "x.htm"])
def test_unsafe_types_are_refused(client, user, name):
    r = upload(client, user.id, name=name)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "unsupported_type"


def test_size_and_quota_limits(app, client, user, settings):
    settings.file_max_bytes = 10
    r = upload(client, user.id, data=b"x" * 11)
    assert r.status_code == 413 and "Narrow the query" in r.json()["detail"]["message"]
    settings.file_max_bytes = 1000
    settings.file_max_per_user = 2
    assert upload(client, user.id).status_code == 200
    assert upload(client, user.id).status_code == 200
    r = upload(client, user.id)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "file_quota"
    settings.file_max_per_user = 100
    settings.file_max_total_bytes_per_user = 20
    r = upload(client, user.id, data=b"y" * 10)
    assert r.status_code == 429 and "in total" in r.json()["detail"]["message"]


def test_empty_and_unknown_or_inactive_users_are_refused(client, user, db):
    assert upload(client, user.id, data=b"").json()["detail"]["code"] == "empty_file"
    assert upload(client, "no-such-user").status_code == 403
    db.get(User, user.id).is_active = False
    db.commit()
    assert upload(client, user.id).status_code == 403


def test_expired_link_is_404_before_cleanup_and_gone_after(client, anon, user, db, settings, frozen):
    url = upload(client, user.id).json()["url"]
    frozen.advance(hours=47, minutes=59)
    assert anon.get(link_path(url)).status_code == 200
    frozen.advance(minutes=1)
    assert anon.get(link_path(url)).status_code == 404  # not served even though cleanup has not run
    row_id = db.scalar(select(GeneratedFile.id))
    assert (fs.files_dir(settings) / row_id).exists()
    assert fs.cleanup(db, settings) == 1
    assert db.scalar(select(GeneratedFile)) is None and not (fs.files_dir(settings) / row_id).exists()


def test_deleting_a_conversation_removes_its_files(user_client, anon, db, settings):
    user = db.scalar(select(User).where(User.email == "user@example.org"))
    conv = user_client.post("/api/conversations", json={}).json()["id"]
    other = Conversation(owner_id=user.id)
    db.add(other)
    db.commit()
    url = upload(user_client, user.id, conversation=conv).json()["url"]
    keep = upload(user_client, user.id, conversation=other.id).json()["url"]
    assert user_client.delete(f"/api/conversations/{conv}").status_code == 204
    assert anon.get(link_path(url)).status_code == 404
    assert anon.get(link_path(keep)).status_code == 200
    # the bytes go with the next cleanup (after the grace period for files being written)
    stale = time.time() - fs.ORPHAN_GRACE_SECONDS - 1
    for p in fs.files_dir(settings).iterdir():
        os.utime(p, (stale, stale))
    db.expire_all()
    assert fs.cleanup(db, settings) == 1
    assert len(list(fs.files_dir(settings).iterdir())) == 1


def test_conversation_of_another_user_is_not_linked(client, user, db):
    other = make_user(db, email="other@example.org")
    conv = Conversation(owner_id=other.id)
    db.add(conv)
    db.commit()
    assert upload(client, user.id, conversation=conv.id).status_code == 200
    assert db.scalar(select(GeneratedFile)).conversation_id is None


def test_deleting_a_user_removes_their_files(admin_client, anon, db):
    target = make_user(db, email="gone@example.org")
    url = upload(admin_client, target.id).json()["url"]
    r = admin_client.request("DELETE", f"/api/admin/users/{target.id}", json={"confirm": "gone@example.org"})
    assert r.status_code == 204
    assert anon.get(link_path(url)).status_code == 404
    assert db.scalar(select(GeneratedFile)) is None


def test_recent_orphans_are_kept_while_being_written(db, settings):
    (fs.files_dir(settings) / "in-progress.part").write_bytes(b"x")
    assert fs.cleanup(db, settings) == 0


def test_public_base_url_prefixes_links(client, user, settings):
    settings.public_base_url = "https://kg.example.org/"
    assert upload(client, user.id).json()["url"].startswith("https://kg.example.org/files/")
