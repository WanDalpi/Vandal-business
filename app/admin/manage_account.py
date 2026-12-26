"""Trusted, out-of-band account lifecycle operations.

Run from a controlled operator environment:
  APP_ENV=production OPERATOR_DATABASE_URL=... python -m app.admin.manage_account --user-id UUID --action disable --reason-code security_review

The operator credential is deliberately separate from DATABASE_URL and
BOOTSTRAP_DATABASE_URL. It must connect as the dedicated vandal_operator role.
"""
import argparse
import os
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import create_engine, text

from app.security.transport import application_environment, validate_database_transport


_REASON_CODES = (
    "security_review",
    "user_request",
    "policy_violation",
    "account_recovery",
    "other",
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Enable or disable a VANDAL user account.")
    parser.add_argument("--user-id", required=True, type=UUID)
    parser.add_argument("--action", required=True, choices=("disable", "enable"))
    parser.add_argument("--reason-code", required=True, choices=_REASON_CODES)
    parser.add_argument("--reason", default="", help="Short non-sensitive operator note (max 500 chars).")
    args = parser.parse_args()
    if len(args.reason) > 500 or any(ch in args.reason for ch in "\r\n\x00"):
        parser.error("--reason must be one line and at most 500 characters.")
    return args


def main() -> None:
    args = _parse_args()
    try:
        environment = application_environment()
    except ValueError:
        raise SystemExit("APP_ENV must be explicitly set to staging or production.") from None
    if environment not in {"staging", "production"}:
        raise SystemExit("Account lifecycle operations are permitted only in Staging or Production.")

    database_url = os.getenv("OPERATOR_DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("OPERATOR_DATABASE_URL is required; never use DATABASE_URL or BOOTSTRAP_DATABASE_URL.")
    try:
        url = validate_database_transport(database_url)
    except Exception:
        raise SystemExit(
            "OPERATOR_DATABASE_URL must use postgresql+psycopg and meet the configured transport-security policy."
        ) from None

    new_status = "disabled" if args.action == "disable" else "active"
    expected_confirmation = f"{args.action.upper()} {args.user_id}"
    confirmation = input(f"Type exactly '{expected_confirmation}' to continue: ")
    if confirmation != expected_confirmation:
        raise SystemExit("Cancelled.")

    engine = create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )
    try:
        with engine.begin() as connection:
            role = connection.execute(
                text(
                    """
                    SELECT
                        session_user,
                        current_user,
                        r.rolsuper,
                        r.rolbypassrls,
                        r.rolcreatedb,
                        r.rolcreaterole,
                        r.rolinherit,
                        r.rolreplication,
                        EXISTS (
                            SELECT 1
                            FROM pg_auth_members AS membership
                            WHERE membership.member = r.oid
                        ) AS has_role_memberships
                    FROM pg_roles AS r
                    WHERE r.rolname = session_user
                    """
                )
            ).mappings().one()
            if (
                role["session_user"] != "vandal_operator"
                or role["current_user"] != "vandal_operator"
                or role["rolsuper"] is not False
                or role["rolbypassrls"] is not True
                or role["rolcreatedb"] is not False
                or role["rolcreaterole"] is not False
                or role["rolinherit"] is not False
                or role["rolreplication"] is not False
                or role["has_role_memberships"] is not False
            ):
                raise SystemExit(
                    "Refusing operation: use the isolated non-superuser vandal_operator role with BYPASSRLS, no elevated attributes, and no role memberships."
                )

            user = connection.execute(
                text("SELECT id, status FROM users WHERE id = :user_id FOR UPDATE"),
                {"user_id": args.user_id},
            ).mappings().first()
            if user is None:
                raise SystemExit("User not found.")
            if user["status"] == new_status:
                print(f"No change: account is already {new_status}.")
                return

            changed_at = datetime.now(timezone.utc)
            connection.execute(
                text(
                    """
                    SELECT
                        set_config('app.operator_reason_code', :reason_code, true),
                        set_config('app.operator_reason', :reason, true)
                    """
                ),
                {"reason_code": args.reason_code, "reason": args.reason},
            )
            connection.execute(
                text(
                    """
                    UPDATE users
                    SET status = :new_status, token_valid_after = :changed_at
                    WHERE id = :user_id
                    """
                ),
                {
                    "new_status": new_status,
                    "changed_at": changed_at,
                    "user_id": args.user_id,
                },
            )
        print(f"Account {args.user_id} is now {new_status}. Database trigger recorded the operator audit event.")
        if args.action == "disable":
            print("Application access is blocked. Also revoke identity-provider sessions/refresh tokens in its admin console.")
        else:
            print("The user must obtain a fresh access token; tokens issued before this change remain invalid.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
