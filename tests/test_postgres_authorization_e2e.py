"""End-to-end OIDC -> PostgreSQL RLS authorization tests."""
import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, BusinessMemoryFact, Company, ConversationMessage, ConversationSummary, ConversationThread, DecisionRun, Membership, PiIdentityLink, PiIdentityLinkAuditEvent, User
from app.main import app
from app.security import oidc
from app.security.rate_limit import close_rate_limit_client


PG_ADMIN_URL = os.getenv("PG_ADMIN_URL", "").strip()
if PG_ADMIN_URL.startswith("postgresql://"):
    PG_ADMIN_URL = PG_ADMIN_URL.replace("postgresql://", "postgresql+psycopg://", 1)
APP_DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
REDIS_URL = os.getenv("REDIS_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not PG_ADMIN_URL or not APP_DATABASE_URL or not REDIS_URL,
    reason="End-to-end tenant authorization requires PostgreSQL admin/app roles and Redis.",
)

ISSUER = "https://vandal-postgres-e2e.example/"
AUDIENCE = "https://api.vandal-postgres-e2e.example"
CLIENT_ID = "vandal-postgres-e2e-client"
_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUBLIC_KEY = _PRIVATE_KEY.public_key()


class FakeJwksClient:
    def get_signing_key_from_jwt(self, _token: str):
        return SimpleNamespace(key=_PUBLIC_KEY)


def make_token(subject: str) -> str:
    now = int(datetime.now(timezone.utc).timestamp())
    return jwt.encode(
        {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": subject,
            "client_id": CLIENT_ID,
            "iat": now,
            "jti": str(uuid.uuid4()),
            "exp": now + 300,
        },
        _PRIVATE_KEY,
        algorithm="RS256",
        headers={"kid": "postgres-e2e-key", "typ": "at+jwt"},
    )


async def send(method: str, path: str, token: str, **kwargs):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(
            method,
            path,
            headers={"Authorization": f"Bearer {token}"},
            **kwargs,
        )


@pytest.fixture
def two_tenants(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", ISSUER)
    monkeypatch.setenv("OIDC_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("OIDC_JWKS_URL", "https://vandal-postgres-e2e.example/.well-known/jwks.json")
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", CLIENT_ID)
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setattr(oidc, "_jwks_client", lambda _url: FakeJwksClient())

    company_a_id, company_b_id = uuid.uuid4(), uuid.uuid4()
    user_a_id, user_b_id = uuid.uuid4(), uuid.uuid4()
    subject_a, subject_b = f"tenant-a-{user_a_id}", f"tenant-b-{user_b_id}"
    admin_engine = create_engine(PG_ADMIN_URL)

    with Session(admin_engine) as db:
        db.add_all([
            Company(
                id=company_a_id,
                company_name="E2E Tenant A",
                industry="Testing",
                services=[],
                policies=[],
                confirmed_facts={},
            ),
            Company(
                id=company_b_id,
                company_name="E2E Tenant B",
                industry="Testing",
                services=[],
                policies=[],
                confirmed_facts={},
            ),
            User(id=user_a_id, issuer=ISSUER, subject=subject_a, status="active"),
            User(id=user_b_id, issuer=ISSUER, subject=subject_b, status="active"),
        ])
        db.flush()
        db.add_all([
            Membership(user_id=user_a_id, company_id=company_a_id, role="owner", is_active=True),
            Membership(user_id=user_b_id, company_id=company_b_id, role="owner", is_active=True),
        ])
        db.commit()

    yield {
        "company_a": company_a_id,
        "company_b": company_b_id,
        "user_a": user_a_id,
        "user_b": user_b_id,
        "token_a": make_token(subject_a),
        "token_b": make_token(subject_b),
    }

    with Session(admin_engine) as db:
        db.execute(delete(PiIdentityLinkAuditEvent).where(
            PiIdentityLinkAuditEvent.user_id.in_([user_a_id, user_b_id])
        ))
        db.execute(delete(PiIdentityLink).where(
            PiIdentityLink.user_id.in_([user_a_id, user_b_id])
        ))
        db.execute(delete(DecisionRun).where(
            DecisionRun.company_id.in_([company_a_id, company_b_id])
        ))
        db.execute(delete(Membership).where(
            Membership.company_id.in_([company_a_id, company_b_id])
        ))
        db.execute(delete(User).where(User.id.in_([user_a_id, user_b_id])))
        db.execute(delete(Company).where(Company.id.in_([company_a_id, company_b_id])))
        db.commit()
    admin_engine.dispose()


def test_oidc_and_postgres_rls_isolate_two_real_tenants_end_to_end(two_tenants):
    async def run():
        try:
            a_own = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}",
                two_tenants["token_a"],
            )
            b_own = await send(
                "GET",
                f"/api/companies/{two_tenants['company_b']}",
                two_tenants["token_b"],
            )
            a_foreign = await send(
                "GET",
                f"/api/companies/{two_tenants['company_b']}",
                two_tenants["token_a"],
            )
            b_foreign = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}",
                two_tenants["token_b"],
            )
            a_roster = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}/members",
                two_tenants["token_a"],
            )
            # Alternate identities through the same SQLAlchemy pool. Transaction-local
            # RLS context from one request must never bleed into the next request.
            a_again = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}",
                two_tenants["token_a"],
            )

            assert a_own.status_code == 200
            assert a_own.json()["company_name"] == "E2E Tenant A"
            assert b_own.status_code == 200
            assert b_own.json()["company_name"] == "E2E Tenant B"
            assert a_foreign.status_code == 404
            assert b_foreign.status_code == 404
            assert a_roster.status_code == 200
            assert len(a_roster.json()) == 1
            assert a_again.status_code == 200
            assert a_again.json()["company_name"] == "E2E Tenant A"

            # Run both tenant identities concurrently through separate request
            # sessions to detect cross-request GUC/context leakage under load.
            a_parallel, b_parallel = await asyncio.gather(
                send("GET", f"/api/companies/{two_tenants['company_a']}", two_tenants["token_a"]),
                send("GET", f"/api/companies/{two_tenants['company_b']}", two_tenants["token_b"]),
            )
            assert a_parallel.status_code == 200
            assert a_parallel.json()["company_name"] == "E2E Tenant A"
            assert b_parallel.status_code == 200
            assert b_parallel.json()["company_name"] == "E2E Tenant B"

            # Exercise the real Redis denylist through the public logout route.
            logout = await send(
                "POST",
                "/api/auth/logout",
                two_tenants["token_a"],
            )
            replay = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}",
                two_tenants["token_a"],
            )
            assert logout.status_code == 200
            assert logout.json()["logged_out"] is True
            assert replay.status_code == 401
        finally:
            # Close the async Redis pool before this test's event loop exits.
            await close_rate_limit_client()

    asyncio.run(run())


def test_draft_and_summary_restore_rls_context_after_model_calls(two_tenants, monkeypatch):
    from app.schemas.employee import EmployeeDraft

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.main.retrieve_knowledge", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        "app.main.create_employee_draft",
        lambda **kwargs: EmployeeDraft(
            understanding="Customer asks about availability.",
            suggested_reply="We will confirm availability.",
            operator_note="Check the schedule.",
            missing_information=[],
            risk_flags=[],
        ),
    )
    monkeypatch.setattr(
        "app.routers.memory.create_conversation_summary",
        lambda messages: "Customer asked about availability; no commitment was made.",
    )

    async def run():
        try:
            first = await send(
                "POST",
                "/api/draft-reply",
                two_tenants["token_a"],
                json={"customer_message": "Can you come next week?"},
            )
            assert first.status_code == 200, first.text
            conversation_id = first.json()["conversation_id"]

            summary = await send(
                "POST",
                f"/api/companies/{two_tenants['company_a']}/conversations/{conversation_id}/summaries/generate",
                two_tenants["token_a"],
            )
            assert summary.status_code == 201, summary.text
            assert summary.json()["status"] == "pending_review"

            continued = await send(
                "POST",
                "/api/draft-reply",
                two_tenants["token_a"],
                json={
                    "conversation_id": conversation_id,
                    "customer_message": "What about Wednesday?",
                },
            )
            assert continued.status_code == 200, continued.text
            assert continued.json()["conversation_id"] == conversation_id

            read = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}/conversations/{conversation_id}",
                two_tenants["token_a"],
            )
            assert read.status_code == 200
            assert len(read.json()["messages"]) == 4
        finally:
            # Close the shared async Redis client before this event loop exits.
            await close_rate_limit_client()

    try:
        asyncio.run(run())
    finally:
        admin_engine = create_engine(PG_ADMIN_URL)
        with Session(admin_engine) as db:
            conversation_ids = db.scalars(
                select(ConversationThread.id).where(
                    ConversationThread.company_id == two_tenants["company_a"]
                )
            ).all()
            if conversation_ids:
                db.execute(
                    delete(ConversationMessage).where(
                        ConversationMessage.thread_id.in_(conversation_ids)
                    )
                )
                db.execute(
                    delete(ConversationSummary).where(
                        ConversationSummary.conversation_id.in_(conversation_ids)
                    )
                )
                db.execute(
                    delete(ConversationThread).where(
                        ConversationThread.id.in_(conversation_ids)
                    )
                )
            db.execute(delete(DecisionRun).where(DecisionRun.company_id == two_tenants["company_a"]))
            db.execute(delete(AuditEvent).where(AuditEvent.company_id == two_tenants["company_a"]))
            db.commit()
        admin_engine.dispose()


def test_conversation_delete_and_expiry_purge_remove_all_dependent_memory(two_tenants, monkeypatch):
    from app.schemas.employee import EmployeeDraft
    from uuid import uuid4

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("app.main.retrieve_knowledge", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        "app.main.create_employee_draft",
        lambda **kwargs: EmployeeDraft(
            understanding="Customer asks about service availability.",
            suggested_reply="We will confirm availability.",
            operator_note="Check the schedule.",
            missing_information=[],
            risk_flags=[],
        ),
    )
    monkeypatch.setattr(
        "app.routers.memory.create_conversation_summary",
        lambda messages: "Customer asked about availability; no commitment was made.",
    )

    employee_id = uuid4()
    employee_subject = f"auth0|retention-employee-{employee_id}"
    deleted_conversation_id = None
    expired_thread_id = uuid4()
    expired_message_id = uuid4()

    async def run():
        try:
            nonlocal deleted_conversation_id
            first = await send(
                "POST",
                "/api/draft-reply",
                two_tenants["token_a"],
                json={"customer_message": "Can you come next week?"},
            )
            assert first.status_code == 200, first.text
            deleted_conversation_id = first.json()["conversation_id"]

            detail = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}/conversations/{deleted_conversation_id}",
                two_tenants["token_a"],
            )
            source_ids = [message["message_id"] for message in detail.json()["messages"]]

            summary = await send(
                "POST",
                f"/api/companies/{two_tenants['company_a']}/conversations/{deleted_conversation_id}/summaries/generate",
                two_tenants["token_a"],
            )
            assert summary.status_code == 201, summary.text

            fact = await send(
                "POST",
                f"/api/companies/{two_tenants['company_a']}/memory/facts",
                two_tenants["token_a"],
                json={
                    "fact_text": "The company offers furniture assembly in Berlin.",
                    "category": "service",
                    "scope": "Berlin service area",
                    "source_conversation_id": deleted_conversation_id,
                    "source_message_ids": source_ids,
                },
            )
            assert fact.status_code == 201, fact.text

            employee_token = make_token(employee_subject)
            denied = await send(
                "DELETE",
                f"/api/companies/{two_tenants['company_a']}/conversations/{deleted_conversation_id}",
                employee_token,
            )
            assert denied.status_code == 404

            deleted = await send(
                "DELETE",
                f"/api/companies/{two_tenants['company_a']}/conversations/{deleted_conversation_id}",
                two_tenants["token_a"],
            )
            assert deleted.status_code == 200, deleted.text
            assert deleted.json()["deleted"] is True
            assert deleted.json()["messages_deleted"] == 2
            assert deleted.json()["summaries_deleted"] == 1
            assert deleted.json()["facts_deleted"] == 1

            missing = await send(
                "GET",
                f"/api/companies/{two_tenants['company_a']}/conversations/{deleted_conversation_id}",
                two_tenants["token_a"],
            )
            assert missing.status_code == 404

            purge = await send(
                "POST",
                f"/api/companies/{two_tenants['company_a']}/conversations/purge-expired",
                two_tenants["token_a"],
                json={"batch_size": 1},
            )
            assert purge.status_code == 200, purge.text
            assert purge.json()["threads_deleted"] == 1
            assert purge.json()["messages_deleted"] == 1
            assert purge.json()["summaries_deleted"] == 1
            assert purge.json()["facts_deleted"] == 1
            assert purge.json()["has_more"] is False
        finally:
            # Close the shared async Redis client before this event loop exits.
            await close_rate_limit_client()

    try:
        admin_engine = create_engine(PG_ADMIN_URL)
        now = datetime.now(timezone.utc)
        with Session(admin_engine) as db:
            db.add(
                User(
                    issuer=ISSUER,
                    subject=employee_subject,
                    status="active",
                    id=employee_id,
                )
            )
            # Persist the referenced user before inserting its membership.
            # This makes the FK dependency explicit and deterministic.
            db.flush()
            db.add(
                Membership(
                    user_id=employee_id,
                    company_id=two_tenants["company_a"],
                    role="employee",
                    is_active=True,
                )
            )
            db.add(
                ConversationThread(
                    id=expired_thread_id,
                    company_id=two_tenants["company_a"],
                    created_by_user_id=two_tenants["user_a"],
                    title="Expired conversation for purge",
                    created_at=now - timedelta(days=40),
                    expires_at=now - timedelta(days=10),
                )
            )
            db.flush()
            db.add(
                ConversationMessage(
                    id=expired_message_id,
                    company_id=two_tenants["company_a"],
                    thread_id=expired_thread_id,
                    actor_user_id=two_tenants["user_a"],
                    sender_type="customer",
                    sequence_number=1,
                    content="Expired source message",
                    created_at=now - timedelta(days=35),
                )
            )
            db.flush()
            db.add(
                ConversationSummary(
                    company_id=two_tenants["company_a"],
                    conversation_id=expired_thread_id,
                    summary_text="Expired summary.",
                    source_message_ids=[str(expired_message_id)],
                    source_through_sequence=1,
                    status="pending_review",
                    created_by_user_id=two_tenants["user_a"],
                    created_at=now - timedelta(days=35),
                    expires_at=now - timedelta(days=10),
                )
            )
            db.add(
                BusinessMemoryFact(
                    company_id=two_tenants["company_a"],
                    fact_text="Expired conversation fact.",
                    category="service",
                    scope="company",
                    status="pending_review",
                    source_type="conversation",
                    source_conversation_id=expired_thread_id,
                    source_message_ids=[str(expired_message_id)],
                    confidence=0.8,
                    created_by_user_id=two_tenants["user_a"],
                    valid_from=now - timedelta(days=35),
                    created_at=now - timedelta(days=35),
                    expires_at=now - timedelta(days=10),
                )
            )
            db.commit()
        asyncio.run(run())
        with Session(admin_engine) as db:
            assert db.scalar(select(ConversationThread.id).where(ConversationThread.id == expired_thread_id)) is None
            assert db.scalar(select(ConversationMessage.id).where(ConversationMessage.id == expired_message_id)) is None
            assert db.scalar(select(ConversationSummary.id).where(ConversationSummary.conversation_id == expired_thread_id)) is None
            assert db.scalar(select(BusinessMemoryFact.id).where(BusinessMemoryFact.source_conversation_id == expired_thread_id)) is None
            db.execute(delete(DecisionRun).where(DecisionRun.company_id == two_tenants["company_a"]))
            db.execute(delete(AuditEvent).where(AuditEvent.company_id == two_tenants["company_a"]))
            db.execute(delete(Membership).where(Membership.user_id == employee_id))
            db.execute(delete(User).where(User.id == employee_id))
            db.commit()
        admin_engine.dispose()
    finally:
        admin_engine = create_engine(PG_ADMIN_URL)
        with Session(admin_engine) as db:
            db.execute(
                delete(BusinessMemoryFact).where(BusinessMemoryFact.company_id == two_tenants["company_a"])
            )
            db.execute(
                delete(ConversationSummary).where(ConversationSummary.company_id == two_tenants["company_a"])
            )
            db.execute(
                delete(ConversationMessage).where(ConversationMessage.company_id == two_tenants["company_a"])
            )
            db.execute(
                delete(ConversationThread).where(ConversationThread.company_id == two_tenants["company_a"])
            )
            db.execute(delete(DecisionRun).where(DecisionRun.company_id == two_tenants["company_a"]))
            db.execute(delete(AuditEvent).where(AuditEvent.company_id == two_tenants["company_a"]))
            db.execute(delete(Membership).where(Membership.user_id == employee_id))
            db.execute(delete(User).where(User.id == employee_id))
            db.commit()
        admin_engine.dispose()


def test_retention_purge_bounds_expired_manual_facts_and_summaries(two_tenants):
    from uuid import uuid4

    admin_engine = create_engine(PG_ADMIN_URL)
    now = datetime.now(timezone.utc)
    thread_ids = [uuid4(), uuid4()]
    message_ids = [uuid4(), uuid4()]
    summary_ids = [uuid4(), uuid4()]
    fact_ids = [uuid4(), uuid4()]

    try:
        with Session(admin_engine) as db:
            for index in range(2):
                db.add(
                    ConversationThread(
                        id=thread_ids[index],
                        company_id=two_tenants["company_a"],
                        created_by_user_id=two_tenants["user_a"],
                        title=f"Active source thread {index}",
                        created_at=now - timedelta(days=3),
                        expires_at=now + timedelta(days=30),
                    )
                )
            db.flush()
            for index in range(2):
                db.add(
                    ConversationMessage(
                        id=message_ids[index],
                        company_id=two_tenants["company_a"],
                        thread_id=thread_ids[index],
                        actor_user_id=two_tenants["user_a"],
                        sender_type="customer",
                        sequence_number=1,
                        content=f"Expired summary source {index}",
                        created_at=now - timedelta(days=2),
                    )
                )
            db.flush()
            for index in range(2):
                db.add(
                    ConversationSummary(
                        id=summary_ids[index],
                        company_id=two_tenants["company_a"],
                        conversation_id=thread_ids[index],
                        summary_text=f"Expired summary {index}.",
                        source_message_ids=[str(message_ids[index])],
                        source_through_sequence=1,
                        status="pending_review",
                        created_by_user_id=two_tenants["user_a"],
                        created_at=now - timedelta(days=2),
                        expires_at=now - timedelta(days=1),
                    )
                )
                db.add(
                    BusinessMemoryFact(
                        id=fact_ids[index],
                        company_id=two_tenants["company_a"],
                        fact_text=f"Expired manual fact {index}.",
                        category="service",
                        scope="company",
                        status="pending_review",
                        source_type="manual",
                        source_conversation_id=None,
                        source_message_ids=[],
                        confidence=0.8,
                        created_by_user_id=two_tenants["user_a"],
                        valid_from=now - timedelta(days=3),
                        created_at=now - timedelta(days=3),
                        expires_at=now - timedelta(days=1),
                    )
                )
            db.commit()

        async def run():
            try:
                first = await send(
                    "POST",
                    f"/api/companies/{two_tenants['company_a']}/conversations/purge-expired",
                    two_tenants["token_a"],
                    json={"batch_size": 1},
                )
                assert first.status_code == 200, first.text
                assert first.json()["facts_deleted"] == 1
                assert first.json()["summaries_deleted"] == 1
                assert first.json()["has_more"] is True

                second = await send(
                    "POST",
                    f"/api/companies/{two_tenants['company_a']}/conversations/purge-expired",
                    two_tenants["token_a"],
                    json={"batch_size": 1},
                )
                assert second.status_code == 200, second.text
                assert second.json()["facts_deleted"] == 1
                assert second.json()["summaries_deleted"] == 1
                assert second.json()["has_more"] is False
            finally:
                await close_rate_limit_client()

        asyncio.run(run())
        with Session(admin_engine) as db:
            assert db.scalars(
                select(BusinessMemoryFact.id).where(BusinessMemoryFact.id.in_(fact_ids))
            ).all() == []
            assert db.scalars(
                select(ConversationSummary.id).where(ConversationSummary.id.in_(summary_ids))
            ).all() == []
    finally:
        with Session(admin_engine) as db:
            db.execute(delete(BusinessMemoryFact).where(BusinessMemoryFact.id.in_(fact_ids)))
            db.execute(delete(ConversationSummary).where(ConversationSummary.id.in_(summary_ids)))
            db.execute(delete(ConversationMessage).where(ConversationMessage.id.in_(message_ids)))
            db.execute(delete(ConversationThread).where(ConversationThread.id.in_(thread_ids)))
            db.execute(delete(AuditEvent).where(AuditEvent.company_id == two_tenants["company_a"]))
            db.commit()
        admin_engine.dispose()



def test_pi_identity_link_is_single_winner_under_concurrent_postgres_requests(two_tenants, monkeypatch):
    from app.services.pi_platform import PiVerifiedUser

    arrivals = 0
    both_verified = asyncio.Event()

    async def verified(_token):
        nonlocal arrivals
        arrivals += 1
        if arrivals == 2:
            both_verified.set()
        await asyncio.wait_for(both_verified.wait(), timeout=5)
        return PiVerifiedUser(uid="pi-concurrent-single-winner", username="sandbox-user")

    monkeypatch.setattr("app.routers.pi_auth.verify_pi_access_token", verified)

    async def run():
        intent_response = await send(
            "POST",
            "/api/pi/auth/link-intent",
            two_tenants["token_a"],
        )
        assert intent_response.status_code == 200, intent_response.text
        intent = intent_response.json()["intent"]
        payload = {
            "intent": intent,
            "accessToken": "synthetic-pi-sandbox-token",
            "confirm": True,
        }
        first, second = await asyncio.gather(
            send("POST", "/api/pi/auth/link", two_tenants["token_a"], json=payload),
            send("POST", "/api/pi/auth/link", two_tenants["token_a"], json=payload),
        )
        assert sorted([first.status_code, second.status_code]) == [200, 409]

        status_response = await send(
            "GET",
            "/api/pi/auth/link-status",
            two_tenants["token_a"],
        )
        assert status_response.status_code == 200
        assert status_response.json()["linked"] is True
        assert status_response.json()["workspace_access"] is False

    asyncio.run(run())

    admin_engine = create_engine(PG_ADMIN_URL)
    try:
        with Session(admin_engine) as db:
            links = db.scalars(
                select(PiIdentityLink).where(
                    PiIdentityLink.user_id == two_tenants["user_a"]
                )
            ).all()
            events = db.scalars(
                select(PiIdentityLinkAuditEvent).where(
                    PiIdentityLinkAuditEvent.user_id == two_tenants["user_a"]
                )
            ).all()
            assert len(links) == 1
            assert links[0].pi_uid == "pi-concurrent-single-winner"
            assert links[0].consumed_at is not None
            assert sum(event.event_type == "pi.identity.linked" for event in events) == 1
            assert sum(event.event_type == "pi.identity.link_failed" for event in events) == 1
    finally:
        admin_engine.dispose()
