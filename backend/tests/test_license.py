import asyncio
import logging
from pathlib import Path

import pytest
from claude_agent_sdk import AssistantMessage, SystemMessage, TextBlock
from cryptography.fernet import Fernet
from sqlalchemy import text

from app.config import Settings
from app.models import KG_OK, KgRepository, LICENSE_CONNECTED, LICENSE_NEEDS_ATTENTION
from app.services import license as lic
from app.services.platform import get_platform
from app.services.secrets_box import RedactingFilter, SecretsBox, redact
from app.agent.token_check import validate_subscription_token

from .agent_fakes import FakeFactory, Hang, result

KEY = "sk-ant-oat01-" + "A" * 80 + "WXYZ"  # subscription token from `claude setup-token`


# ---------- 4.1 ----------

def test_secrets_round_trip(settings):
    box = SecretsBox(settings)
    ct = box.encrypt(KEY)
    assert KEY not in ct and box.decrypt(ct) == KEY


def test_ciphertext_unusable_without_master_key(settings):
    ct = SecretsBox(settings).encrypt(KEY)
    other = Settings(**{**settings.model_dump(), "secrets_encryption_key": Fernet.generate_key().decode(),
                        "_env_file": None})
    with pytest.raises(ValueError):
        SecretsBox(other).decrypt(ct)


def test_logged_key_is_redacted(caplog):
    logger = logging.getLogger("app.test_redaction")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="app.test_redaction"):
        logger.info("calling with key %s", KEY)
    assert KEY not in caplog.text and "sk-ant-[REDACTED]" in caplog.text
    assert redact(f"x {KEY} y") == "x sk-ant-[REDACTED] y"


# ---------- token format ----------

@pytest.mark.parametrize("value,problem", [
    (KEY, None),
    ("sk-ant-api03-" + "A" * 80, lic.FORMAT_CONSOLE_KEY),
    ("sk-ant-oat01-short", lic.FORMAT_NOT_A_TOKEN),
    ("hello world " * 5, lic.FORMAT_NOT_A_TOKEN),
    (KEY[:30] + " " + KEY[30:], lic.FORMAT_NOT_A_TOKEN),
])
def test_token_format(value, problem):
    assert lic.check_token_format(value) == problem


# ---------- 1.2 validation: one minimal headless turn, through a fake CLI ----------

def _init(source="none"):
    return SystemMessage(subtype="init", data={"session_id": "s", "apiKeySource": source})


def _validate(settings, script, **kw):
    factory = FakeFactory(script)
    outcome = asyncio.run(validate_subscription_token(KEY, settings=settings, driver_factory=factory, **kw))
    return outcome, factory


def test_validation_accepts_a_token_that_authenticates(settings):
    outcome, factory = _validate(settings, [_init(), result(usage={"input_tokens": 5, "output_tokens": 1})])
    assert outcome.outcome == lic.VALID
    opts = factory.drivers[0].options
    # Only the candidate token can authenticate, and the turn can do nothing but answer.
    assert opts.env["CLAUDE_CODE_OAUTH_TOKEN"] == KEY and opts.env["ANTHROPIC_API_KEY"] == ""
    assert opts.tools == [] and opts.allowed_tools == [] and opts.mcp_servers == {}
    assert opts.strict_mcp_config and opts.setting_sources == [] and opts.max_turns == 1
    assert "kgp-token-check-" in opts.env["CLAUDE_CONFIG_DIR"] and opts.cwd == opts.env["CLAUDE_CONFIG_DIR"]
    assert not Path(opts.cwd).exists()  # the scratch config dir is removed afterwards


@pytest.mark.parametrize("script,expected", [
    ([_init(), AssistantMessage(content=[TextBlock("OAuth access token is invalid")], model="<synthetic>",
                                error="authentication_failed"), result(is_error=True, api_error_status=401)],
     lic.REJECTED),
    ([_init(), AssistantMessage(content=[], model="<synthetic>", error="billing_error"),
      result(is_error=True, api_error_status=402)], lic.REJECTED),
    ([_init(), result(is_error=True, api_error_status=403)], lic.REJECTED),
    ([_init(), AssistantMessage(content=[], model="<synthetic>", error="rate_limit"),
      result(is_error=True, api_error_status=429)], lic.VALID),
    ([_init(), result(is_error=True, api_error_status=529)], lic.UNAVAILABLE),
    ([_init()], lic.UNAVAILABLE),
    ([ConnectionError("cli could not start")], lic.UNAVAILABLE),
])
def test_validation_outcomes(settings, script, expected):
    assert _validate(settings, script)[0].outcome == expected


def test_validation_timeout_is_unavailable(settings):
    assert _validate(settings, [_init(), Hang(honour_interrupt=False)], timeout=0.05)[0].outcome == lic.UNAVAILABLE


def test_validation_stops_when_another_credential_would_be_used(settings):
    # init arrives before any API call; the check stops there and never accepts the token.
    outcome, _ = _validate(settings, [_init("ANTHROPIC_API_KEY"), Hang(honour_interrupt=False)], timeout=5)
    assert outcome.outcome == lic.UNAVAILABLE and "ANTHROPIC_API_KEY" in outcome.detail


# ---------- 4.2 endpoints ----------

def _use_validator(app, outcome):
    calls = []

    async def validator(token):
        calls.append(token)
        return lic.ValidationResult(outcome)

    app.state.license_validator = validator
    return calls


def test_put_valid_key_stored_encrypted_and_masked(admin_client, app, db):
    _use_validator(app, lic.VALID)
    r = admin_client.put("/api/admin/license", json={"token": KEY})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "connected" and body["masked_token"] == "…WXYZ"
    assert body["connected_by"] == "root@example.org" and body["connected_at"]
    assert body["setup_command"] == "claude setup-token"
    assert KEY not in r.text and KEY not in admin_client.get("/api/admin/license").text
    raw = db.execute(text("select * from platform_settings")).mappings().one()
    assert all(KEY not in str(v) for v in raw.values())
    loaded = lic.load_license(db, app.state.secrets)
    assert loaded.token == KEY and loaded.generation == 1


def test_put_rejected_key_not_stored(admin_client, app, db):
    _use_validator(app, lic.REJECTED)
    r = admin_client.put("/api/admin/license", json={"token": KEY})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "license_rejected"
    assert admin_client.get("/api/admin/license").json()["status"] == "not_connected"


@pytest.mark.parametrize("value,code", [
    ("sk-ant-api03-" + "A" * 80 + "WXYZ", "console_key_not_accepted"),
    ("not a token", "license_rejected"),
    ("   ", "license_rejected"),
])
def test_put_wrong_format_rejected_without_validation(admin_client, app, value, code):
    calls = _use_validator(app, lic.VALID)
    r = admin_client.put("/api/admin/license", json={"token": value})
    assert r.status_code == 400 and r.json()["detail"]["code"] == code
    assert calls == [] and admin_client.get("/api/admin/license").json()["status"] == "not_connected"
    if code == "console_key_not_accepted":
        assert "claude setup-token" in r.json()["detail"]["message"]


def test_put_unreachable_not_stored(admin_client, app):
    _use_validator(app, lic.UNAVAILABLE)
    r = admin_client.put("/api/admin/license", json={"token": KEY})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "validation_unavailable"
    assert admin_client.get("/api/admin/license").json()["status"] == "not_connected"


def test_replace_and_remove(admin_client, app, db):
    _use_validator(app, lic.VALID)
    admin_client.put("/api/admin/license", json={"token": KEY})
    key2 = KEY[:-4] + "9999"
    assert admin_client.put("/api/admin/license", json={"token": key2}).json()["masked_token"] == "…9999"
    db.expire_all()
    assert lic.load_license(db, app.state.secrets).token == key2
    r = admin_client.delete("/api/admin/license")
    assert r.json()["status"] == "not_connected" and r.json()["masked_token"] is None
    db.expire_all()
    assert get_platform(db).license_ciphertext is None
    actions = [a["action"] for a in admin_client.get("/api/admin/audit").json()]
    assert actions[:3] == ["license.remove", "license.replace", "license.connect"]
    assert KEY not in str(admin_client.get("/api/admin/audit").json())


def test_license_admin_only(user_client):
    assert user_client.get("/api/admin/license").status_code == 403
    assert user_client.put("/api/admin/license", json={"token": KEY}).status_code == 403


# ---------- 4.3 status transitions + /api/status ----------

def _connect(db, app):
    lic.store_license(db, app.state.secrets, KEY, actor=type("A", (), {"email": "root@example.org"})())
    db.commit()


@pytest.mark.parametrize("code,attention", [("authentication_failed", True), ("billing_error", True),
                                            ("rate_limit", False), ("server_error", False), ("unknown", False)])
def test_run_error_transitions(app, db, code, attention):
    _connect(db, app)
    assert lic.apply_run_error(db, code) is attention
    db.commit()
    ps = get_platform(db)
    assert ps.license_status == (LICENSE_NEEDS_ATTENTION if attention else LICENSE_CONNECTED)


def test_error_for_replaced_token_ignored(app, db):
    _connect(db, app)
    old_gen = get_platform(db).license_generation
    _connect(db, app)  # admin replaced the token meanwhile (even with the same value)
    assert lic.apply_run_error(db, "authentication_failed", used_generation=old_gen) is False
    db.commit()
    assert get_platform(db).license_status == LICENSE_CONNECTED
    assert lic.apply_run_error(db, "authentication_failed", used_generation=old_gen + 1) is True


def test_failed_replacement_keeps_current_token(admin_client, app, db):
    _use_validator(app, lic.VALID)
    admin_client.put("/api/admin/license", json={"token": KEY})
    _use_validator(app, lic.REJECTED)
    assert admin_client.put("/api/admin/license", json={"token": KEY[:-4] + "0000"}).status_code == 400
    db.expire_all()
    assert lic.load_license(db, app.state.secrets).token == KEY
    assert admin_client.get("/api/admin/license").json()["masked_token"] == "…WXYZ"


def test_token_never_logged(admin_client, app, caplog):
    _use_validator(app, lic.VALID)
    with caplog.at_level(logging.DEBUG):
        admin_client.put("/api/admin/license", json={"token": KEY})
        admin_client.put("/api/admin/license", json={"token": "sk-ant-api03-" + "Q" * 80})
    assert KEY not in caplog.text


def _enable_kg(db):
    ps = get_platform(db)
    ps.kg_status = KG_OK
    db.add(KgRepository(id="projects", display_name="Projects"))
    db.commit()


def test_status_user_and_admin_views(app, db, user_client, admin_client):
    r = user_client.get("/api/status").json()
    assert r["can_chat"] is False and r["code"] == "assistant_not_configured"
    assert r["message"] == "The assistant is not configured yet. Contact your administrator."
    assert "admin" not in r
    _connect(db, app)
    assert user_client.get("/api/status").json()["code"] == "no_knowledge_graph"
    _enable_kg(db)
    assert user_client.get("/api/status").json()["can_chat"] is True
    lic.apply_run_error(db, "authentication_failed")
    db.commit()
    r = user_client.get("/api/status").json()
    assert r["code"] == "assistant_unavailable" and "temporarily unavailable" in r["message"]
    assert "admin" not in r and "rejected" not in str(r)
    a = admin_client.get("/api/status").json()
    assert a["admin"]["license_status"] == "needs_attention" and "rejected" in a["admin"]["license_reason"]
