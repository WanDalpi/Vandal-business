"""One-time owner bootstrap: APP_ENV=staging (or production) python -m app.admin.bootstrap_owner.

Run only from a trusted operator environment with a restricted database URL.
The external issuer and subject must come from the identity provider's trusted
admin console. This command never accepts email as an identity key.
"""
import argparse
import os
from getpass import getpass
from urllib.parse import urlparse

from sqlalchemy import select, text

from app.db.models import AuditEvent, Company, Membership, User
from app.db.session import _session_factory
from app.security.transport import application_environment


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first VANDAL company owner.")
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--company-name", required=True)
    parser.add_argument("--industry", required=True)
    args = parser.parse_args()

    try:
        environment = application_environment()
    except ValueError:
        raise SystemExit("APP_ENV must be explicitly set to staging or production.") from None
    if environment not in {"staging", "production"}:
        raise SystemExit("Owner bootstrap is permitted only in Staging or Production.")

    database_url = os.getenv("BOOTSTRAP_DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("BOOTSTRAP_DATABASE_URL is required; do not use the restricted application connection.")
    issuer_parts = urlparse(args.issuer)
    if issuer_parts.scheme != "https" or not issuer_parts.netloc or issuer_parts.query or issuer_parts.fragment:
        raise SystemExit("Issuer must be the exact HTTPS issuer URL.")
    if not args.subject.strip() or args.subject != args.subject.strip():
        raise SystemExit("Subject must be the exact non-empty OIDC subject.")
    confirmation = getpass("Type BOOTSTRAP-OWNER to confirm this one-time operation: ")
    if confirmation != "BOOTSTRAP-OWNER":
        raise SystemExit("Cancelled.")

    factory = _session_factory(database_url)
    with factory.begin() as db:
        role = db.execute(
            text(
                """
                SELECT session_user, current_user, r.rolsuper, r.rolbypassrls,
                       r.rolcreatedb, r.rolcreaterole, r.rolinherit, r.rolreplication,
                       EXISTS (
                           SELECT 1 FROM pg_auth_members AS m
                           WHERE m.member = r.oid
                       ) AS has_role_memberships
                FROM pg_roles AS r
                WHERE r.rolname = session_user
                """
            )
        ).mappings().one()
        if (
            role["session_user"] != "vandal_bootstrap"
            or role["current_user"] != "vandal_bootstrap"
            or role["rolsuper"] is not False
            or role["rolbypassrls"] is not True
            or role["rolcreatedb"] is not False
            or role["rolcreaterole"] is not False
            or role["rolinherit"] is not False
            or role["rolreplication"] is not False
            or role["has_role_memberships"] is not False
        ):
            raise SystemExit(
                "Refusing operation: connect as the dedicated non-superuser vandal_bootstrap role with BYPASSRLS."
            )

        # Serialize first-owner bootstrap attempts so concurrent commands cannot
        # both observe an empty users table and create separate initial owners.
        db.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": 7413998201284551})
        any_user = db.scalar(select(User.id).limit(1))
        if any_user is not None:
            raise SystemExit("Bootstrap is allowed only while the users table is empty.")
        company = Company(company_name=args.company_name, industry=args.industry)
        user = User(issuer=args.issuer, subject=args.subject, status="active")
        db.add_all([company, user])
        db.flush()
        db.add(Membership(user_id=user.id, company_id=company.id, role="owner", is_active=True))
        db.add(
            AuditEvent(
                company_id=company.id,
                actor_user_id=user.id,
                event_type="company.owner_bootstrapped",
                target_type="user",
                target_id=str(user.id),
                details={"source": "one_time_bootstrap"},
            )
        )
        company_id = company.id
    print(f"Owner and company created. Company ID: {company_id}")


if __name__ == "__main__":
    main()
