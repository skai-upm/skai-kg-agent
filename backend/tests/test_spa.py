"""8.7: the backend serves the built SPA, same-origin, without shadowing the API."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def spa_client(settings, engine, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html><div id=root></div>")
    (static / "assets" / "app-abc123.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside")
    app = create_app(settings.model_copy(update={"static_dir": static}))
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("path", ["/", "/login", "/c/123", "/admin/users"])
def test_client_routes_get_index(spa_client, path):
    r = spa_client.get(path)
    assert r.status_code == 200 and "id=root" in r.text
    assert r.headers["cache-control"] == "no-cache"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_assets_are_served_and_cached(spa_client):
    r = spa_client.get("/assets/app-abc123.js")
    assert r.status_code == 200 and r.text == "console.log(1)"
    assert "immutable" in r.headers["cache-control"]


def test_api_is_not_shadowed(spa_client):
    assert spa_client.get("/api/auth/me").status_code == 401
    r = spa_client.get("/api/does-not-exist")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"
    assert spa_client.get("/healthz").json() == {"status": "ok"}


def test_no_path_traversal(spa_client):
    r = spa_client.get("/..%2fsecret.txt")
    assert "outside" not in r.text
    r = spa_client.get("/assets/../../secret.txt")
    assert "outside" not in r.text


def test_missing_build_fails_fast(settings, engine, tmp_path):
    with pytest.raises(RuntimeError):
        create_app(settings.model_copy(update={"static_dir": tmp_path / "nope"}))
