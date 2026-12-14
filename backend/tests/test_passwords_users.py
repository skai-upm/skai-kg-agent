import pytest
from sqlalchemy import text

from app.services.passwords import PasswordPolicyError, hash_password, verify_password
from app.services.users import DuplicateLoginError, create_user

from .conftest import PW


def test_short_password_rejected():
    with pytest.raises(PasswordPolicyError, match="at least 12"):
        hash_password("short-pw")


def test_hash_is_argon2id_and_verifies():
    h = hash_password(PW)
    assert h.startswith("$argon2id$")
    assert verify_password(h, PW)
    assert not verify_password(h, PW + "x")
    assert not verify_password(None, PW)


def test_duplicate_login_different_case(db):
    create_user(db, email="Alice@Example.org", display_name="A", password=PW)
    db.commit()
    with pytest.raises(DuplicateLoginError):
        create_user(db, email="alice@EXAMPLE.ORG", display_name="A2", password=PW)


def test_no_plaintext_stored(db):
    create_user(db, email="bob@example.org", display_name="B", password=PW)
    db.commit()
    row = db.execute(text("select * from users where email='bob@example.org'")).mappings().one()
    assert all(PW not in str(v) for v in row.values())
