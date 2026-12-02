import argparse

from app.api.invites import create_invite
from app.config import get_settings
from app.db import get_session_factory
from app.models import Organization


def create_org_admin(org_name: str) -> str:
    settings = get_settings()
    with get_session_factory()() as db:
        org = Organization(name=org_name)
        db.add(org)
        db.commit()
        return create_invite(db, org.id, "admin", None, settings)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-org-admin", help="create an organization and print an admin invite link")
    p.add_argument("--org", required=True)
    args = parser.parse_args(argv)
    if args.command == "create-org-admin":
        print(create_org_admin(args.org))


if __name__ == "__main__":
    main()
