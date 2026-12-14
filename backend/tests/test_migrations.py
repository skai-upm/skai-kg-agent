"""Migration 0002: switch from a Console API key to the subscription token."""
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def migrate(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg, create_engine(url)


def test_upgrade_clears_console_key_and_keeps_usage(migrate):
    cfg, engine = migrate
    command.upgrade(cfg, "0001")
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO platform_settings (id, license_ciphertext, license_last4, license_status, "
            "license_connected_by, license_connected_at, kg_status, updated_at) VALUES "
            "(1, 'gAAAA-console-ciphertext', 'WXYZ', 'connected', 'root@example.org', "
            "'2026-12-01 10:00:00', 'ok', '2026-12-01 10:00:00')"))
        c.execute(text(
            "INSERT INTO usage_records (user_email, input_tokens, output_tokens, cache_read_tokens, "
            "cache_creation_tokens, cost_usd, created_at) VALUES "
            "('a@example.org', 10, 5, 0, 0, 0.42, '2026-12-01 10:00:00')"))

    command.upgrade(cfg, "head")
    with engine.connect() as c:
        ps = c.execute(text("SELECT * FROM platform_settings")).mappings().one()
        assert ps["license_ciphertext"] is None and ps["license_last4"] is None
        assert ps["license_status"] == "not_connected" and ps["license_connected_by"] is None
        assert ps["license_generation"] == 1 and ps["kg_status"] == "ok"  # other settings kept
        u = c.execute(text("SELECT * FROM usage_records")).mappings().one()
        assert u["cost_usd"] == 0.42 and u["cost_kind"] == "console"  # historical cost kept and labelled

    # Downgrade and upgrade again: still consistent, nothing left to clear.
    command.downgrade(cfg, "0001")
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        ps = c.execute(text("SELECT * FROM platform_settings")).mappings().one()
        assert ps["license_ciphertext"] is None and ps["license_status"] == "not_connected"
        assert c.execute(text("SELECT count(*) FROM usage_records")).scalar() == 1


def test_upgrade_on_empty_database(migrate):
    cfg, engine = migrate
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM platform_settings")).scalar() == 0


def test_0003_round_trip_and_downgrade_blocks_accepted_endpoint(migrate):
    cfg, engine = migrate
    command.upgrade(cfg, "head")
    with engine.begin() as c:
        c.execute(text(
            "INSERT INTO platform_settings (id, license_status, license_generation, kg_status, kg_base_url, "
            "kg_write_accepted_for, kg_write_accepted_by, kg_writable_repos, updated_at) VALUES "
            "(1, 'not_connected', 0, 'ok', 'http://g:7200', 'abc', 'root@example.org', '[\"projects\"]', "
            "'2026-12-01 10:00:00')"))
        c.execute(text("INSERT INTO write_attempts (user_email, tool, query, created_at) VALUES "
                       "('a@example.org', 'sparql_query', 'DROP ALL', '2026-12-01 10:00:00')"))
    command.downgrade(cfg, "0002")
    with engine.connect() as c:
        assert c.execute(text("SELECT kg_status FROM platform_settings")).scalar() == "unsafe"
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM write_attempts")).scalar() == 0


def test_0004_adds_and_drops_the_conversation_fingerprint(migrate):
    cfg, engine = migrate
    command.upgrade(cfg, "head")
    with engine.begin() as c:
        c.execute(text("INSERT INTO users (id, email, display_name, password_hash, role, is_active, must_change_password, "
                       "quota_custom, created_at, updated_at) VALUES ('u1', 'a@example.org', 'A', 'x', 'user', true, "
                       "false, false, '2026-12-01 10:00:00', '2026-12-01 10:00:00')"))
        c.execute(text("INSERT INTO conversations (id, owner_id, title, title_is_custom, created_at, updated_at) "
                       "VALUES ('c1', 'u1', 't', false, '2026-12-01 10:00:00', '2026-12-01 10:00:00')"))
        assert c.execute(text("SELECT repos_fingerprint FROM conversations")).scalar() is None
    command.downgrade(cfg, "0003")
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM conversations")).scalar() == 1


def test_0005_generated_files_round_trip(migrate):
    cfg, engine = migrate
    command.upgrade(cfg, "head")
    with engine.begin() as c:
        c.execute(text("INSERT INTO users (id, email, display_name, password_hash, role, is_active, must_change_password, "
                       "quota_custom, created_at, updated_at) VALUES ('u1', 'a@example.org', 'A', 'x', 'user', true, "
                       "false, false, '2026-12-01 10:00:00', '2026-12-01 10:00:00')"))
        c.execute(text("INSERT INTO generated_files (id, token_hash, user_id, filename, media_type, size_bytes, "
                       "created_at, expires_at) VALUES ('f1', 'h', 'u1', 'a.csv', 'text/csv', 3, "
                       "'2026-12-01 10:00:00', '2026-12-03 10:00:00')"))
    command.downgrade(cfg, "0004")
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM generated_files")).scalar() == 0
