"""One-time owner bootstrap: python -m app.admin.bootstrap_owner.

Run only from a trusted operator environment with a restricted database URL.
The external issuer and subject must come from the identity provider's trusted
admin console. This command never accepts email as an identity key.
"""
import argparse
import os
from getpass import getpass

from sqlalchemy import select

from app.db.models import Base, Company, Membership, User
from app.db.session import _session_factory


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first VANDAL company owner.")
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--company-name", required=True)
    parser.add_argument("--industry", required=True)
    args = parser.parse_args()

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("DATABASE_URL is required.")
    confirmation = getpass("Type BOOTSTRAP-OWNER to confirm this one-time operation: ")
    if confirmation != "BOOTSTRAP-OWNER":
        raise SystemExit("Cancelled.")

    factory = _session_factory(database_url)
    with factory.begin() as db:
        existing = db.scalar(select(User).where(User.issuer == args.issuer, User.subject == args.subject))
        if existing is not None:
            raise SystemExit("This external identity is already provisioned.")
        company = Company(company_name=args.company_name, industry=args.industry)
        user = User(issuer=args.issuer, subject=args.subject, status="active")
        db.add_all([company, user])
        db.flush()
        db.add(Membership(user_id=user.id, company_id=company.id, role="owner", is_active=True))
    print("Owner and company created. Store the generated company ID securely in your admin records.")


if __name__ == "__main__":
    main()
