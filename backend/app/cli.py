"""Operator CLI: `kg-admin create-admin` and `kg-admin reset-password` (recovery paths)."""
import argparse
import getpass
import sys

from .config import get_settings
from .db import init_engine, session_scope
from .models import ROLE_ADMIN
from .services.passwords import PasswordPolicyError
from .services.users import DuplicateLoginError, create_user, get_by_email, revoke_sessions, set_password


def _read_password(args) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("New password: ")
    if getpass.getpass("Repeat password: ") != first:
        raise SystemExit("Passwords do not match.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kg-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ca = sub.add_parser("create-admin", help="create an administrator account")
    ca.add_argument("--email", required=True)
    ca.add_argument("--name", default="Administrator")
    ca.add_argument("--password-stdin", action="store_true", help="read the password from stdin")
    rp = sub.add_parser("reset-password", help="reset an account password and sign it out everywhere")
    rp.add_argument("--email", required=True)
    rp.add_argument("--password-stdin", action="store_true")
    args = parser.parse_args(argv)

    init_engine(get_settings().database_url)
    password = _read_password(args)
    try:
        with session_scope() as db:
            if args.cmd == "create-admin":
                u = create_user(db, email=args.email, display_name=args.name, password=password,
                                role=ROLE_ADMIN, must_change_password=True)
                print(f"Created administrator {u.email}. A password change is required at first sign-in.")
            else:
                u = get_by_email(db, args.email)
                if u is None:
                    print("No such account.", file=sys.stderr)
                    return 1
                set_password(db, u, password, must_change=True)
                n = revoke_sessions(db, u.id)
                print(f"Password reset for {u.email}; {n} session(s) signed out.")
    except (PasswordPolicyError, DuplicateLoginError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
