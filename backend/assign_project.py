"""Admin-only migration for a specific project created before accounts existed."""

import argparse
from sqlalchemy import select
from .accounts import Account, Ownership
from .db import Project, Session, init_db


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project")
    parser.add_argument("--username")
    args = parser.parse_args()
    init_db()
    with Session.begin() as db:
        available = select(Project).outerjoin(Ownership).where(Ownership.account_id.is_(None), Project.demo.is_(False))
        if not args.project and not args.username:
            for item in db.scalars(available):
                print(item.id, item.name)
            return
        if not args.project or not args.username:
            parser.error("Supply both --project and --username.")
        account = db.scalar(select(Account).where(Account.username == args.username.lower()))
        project = db.scalar(available.where(Project.id == args.project))
        if not project or not account:
            parser.error("Choose an unassigned project and an existing account.")
        db.add(Ownership(account_id=account.id, project_id=project.id))


if __name__ == "__main__":
    main()
