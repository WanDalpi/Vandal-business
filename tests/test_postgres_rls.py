import os
import uuid

import pytest
from sqlalchemy import create_engine, func, select, text, update, delete
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Company, Membership, User


ADMIN_URL = os.getenv("MIGRATION_DATABASE_URL", "").strip()
APP_URL = os.getenv("DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not ADMIN_URL or not APP_URL,
    reason="PostgreSQL RLS integration test requires MIGRATION_DATABASE_URL and DATABASE_URL.",
)


@pytest.fixture
def tenant_records():
    admin_engine = create_engine(ADMIN_URL)
    company_a_id = uuid.uuid4()
    company_b_id = uuid.uuid4()
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()
    coworker_id = uuid.uuid4()
    audit_a_id = uuid.uuid4()
    audit_b_id = uuid.uuid4()

    with Session(admin_engine) as db:
        company_a = Company(
            id=company_a_id,
            company_name="Tenant A",
            industry="Testing",
            services=[],
            policies=[],
            confirmed_facts={},
        )
        company_b = Company(
            id=company_b_id,
            company_name="Tenant B",
            industry="Testing",
            services=[],
            policies=[],
            confirmed_facts={},
        )
        user_a = User(id=user_a_id, issuer="https://issuer.test/", subject=f"user-a-{user_a_id}")
        user_b = User(id=user_b_id, issuer="https://issuer.test/", subject=f"user-b-{user_b_id}")
        coworker = User(id=coworker_id, issuer="https://issuer.test/", subject=f"coworker-{coworker_id}")
        db.add_all([company_a, company_b, user_a, user_b, coworker])
        db.flush()
        db.add_all([
            Membership(user_id=user_a_id, company_id=company_a_id, role="owner", is_active=True),
            Membership(user_id=coworker_id, company_id=company_a_id, role="employee", is_active=True),
            Membership(user_id=user_b_id, company_id=company_b_id, role="owner", is_active=True),
            AuditEvent(
                id=audit_a_id, company_id=company_a_id, actor_user_id=user_a_id,
                event_type="test.seeded", target_type="company", target_id=str(company_a_id),
                details={"fixture": True},
            ),
            AuditEvent(
                id=audit_b_id, company_id=company_b_id, actor_user_id=user_b_id,
                event_type="test.seeded", target_type="company", target_id=str(company_b_id),
                details={"fixture": True},
            ),
        ])
        db.commit()

    yield {
        "company_a": company_a_id,
        "company_b": company_b_id,
        "user_a": user_a_id,
        "user_b": user_b_id,
        "audit_a": audit_a_id,
        "audit_b": audit_b_id,
    }

    with Session(admin_engine) as db:
        db.execute(AuditEvent.__table__.delete().where(AuditEvent.company_id.in_([company_a_id, company_b_id])))
        db.execute(
            Membership.__table__.delete().where(
                Membership.company_id.in_([company_a_id, company_b_id])
            )
        )
        db.execute(User.__table__.delete().where(User.id.in_([user_a_id, user_b_id, coworker_id])))
        db.execute(Company.__table__.delete().where(Company.id.in_([company_a_id, company_b_id])))
        db.commit()
    admin_engine.dispose()


def _set_context(db: Session, *, user_id: uuid.UUID, company_id: uuid.UUID | None = None):
    db.execute(select(func.set_config("app.user_id", str(user_id), True)))
    if company_id is not None:
        db.execute(select(func.set_config("app.company_id", str(company_id), True)))


def test_application_connection_is_not_a_rls_bypass_role(tenant_records):
    engine = create_engine(APP_URL)
    with engine.connect() as connection:
        privileges = connection.execute(
            text(
                """
                SELECT r.rolsuper, r.rolbypassrls
                FROM pg_roles AS r
                WHERE r.rolname = current_user
                """
            )
        ).one()
        assert privileges.rolsuper is False
        assert privileges.rolbypassrls is False
    engine.dispose()


def test_rls_denies_access_without_context_and_isolates_users(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        assert db.scalars(select(Membership)).all() == []
        assert db.scalars(select(Company)).all() == []
        assert db.scalars(select(AuditEvent)).all() == []

        _set_context(db, user_id=tenant_records["user_a"])
        memberships = db.scalars(select(Membership)).all()
        assert len(memberships) == 1
        assert memberships[0].company_id == tenant_records["company_a"]

        visible_companies = db.scalars(select(Company)).all()
        assert [company.id for company in visible_companies] == [tenant_records["company_a"]]
        db.rollback()
    engine.dispose()


def test_rls_company_context_limits_roster_and_blocks_cross_tenant_writes(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        roster = db.scalars(
            select(Membership).where(Membership.company_id == tenant_records["company_a"])
        ).all()
        assert len(roster) == 2

        foreign_company = db.scalar(
            select(Company).where(Company.id == tenant_records["company_b"])
        )
        assert foreign_company is None

        result = db.execute(
            update(Company)
            .where(Company.id == tenant_records["company_b"])
            .values(company_name="Compromised")
        )
        assert result.rowcount == 0
        db.rollback()
    engine.dispose()


def test_rls_rejects_insert_outside_selected_tenant(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            Company(
                id=uuid.uuid4(),
                company_name="Unauthorized tenant",
                industry="Testing",
                services=[],
                policies=[],
                confirmed_facts={},
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()
    engine.dispose()


def test_audit_events_are_tenant_scoped_and_append_only(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        visible = db.scalars(select(AuditEvent)).all()
        assert [event.id for event in visible] == [tenant_records["audit_a"]]

        changed = db.execute(
            update(AuditEvent)
            .where(AuditEvent.id == tenant_records["audit_a"])
            .values(event_type="audit.tampered")
        )
        assert changed.rowcount == 0

        removed = db.execute(
            delete(AuditEvent).where(AuditEvent.id == tenant_records["audit_a"])
        )
        assert removed.rowcount == 0
        db.rollback()
    engine.dispose()


def test_audit_event_insert_requires_selected_company_and_authenticated_actor(tenant_records):
    engine = create_engine(APP_URL)
    with Session(engine) as db:
        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            AuditEvent(
                company_id=tenant_records["company_a"],
                actor_user_id=tenant_records["user_b"],
                event_type="membership.role_changed",
                details={"role": "admin"},
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            AuditEvent(
                company_id=tenant_records["company_b"],
                actor_user_id=tenant_records["user_a"],
                event_type="membership.role_changed",
                details={"role": "admin"},
            )
        )
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()

        _set_context(
            db,
            user_id=tenant_records["user_a"],
            company_id=tenant_records["company_a"],
        )
        db.add(
            AuditEvent(
                company_id=tenant_records["company_a"],
                actor_user_id=tenant_records["user_a"],
                event_type="membership.role_changed",
                details={"role": "admin"},
            )
        )
        db.commit()
    engine.dispose()
