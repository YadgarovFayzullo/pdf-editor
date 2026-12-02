import argparse
import os
import sys

from app.api.invites import create_invite
from app.config import get_settings
from app.db import get_session_factory
from app.auth import hash_password
from app.models import Organization, User


def create_org_admin(org_name: str) -> str:
    settings = get_settings()
    with get_session_factory()() as db:
        org = Organization(name=org_name)
        db.add(org)
        db.commit()
        return create_invite(db, org.id, "admin", None, settings)


def create_test_admin(org_name: str, email: str, password: str) -> None:
    """Заводит организацию и администратора с известным паролем — только для сквозных тестов."""
    if os.environ.get("ENV") != "test":
        sys.exit("--password is only allowed when ENV=test")
    with get_session_factory()() as db:
        org = Organization(name=org_name)
        db.add(org)
        db.flush()
        db.add(User(org_id=org.id, email=email, password_hash=hash_password(password), role="admin"))
        db.commit()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-org-admin", help="create an organization and print an admin invite link")
    p.add_argument("--org", required=True)
    p.add_argument("--email", help="with --password: admin email (tests only)")
    p.add_argument("--password", help="create the admin directly with this password (ENV=test only)")
    args = parser.parse_args(argv)
    if args.command == "create-org-admin":
        if args.password is not None:
            if not args.email:
                parser.error("--password requires --email")
            create_test_admin(args.org, args.email, args.password)
        else:
            print(create_org_admin(args.org))


if __name__ == "__main__":
    main()
