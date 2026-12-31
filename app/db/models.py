from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, JSON, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import Uuid
from pgvector.sqlalchemy import Vector


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("issuer", "subject", name="uq_users_issuer_subject"),
        CheckConstraint("status IN ('active', 'disabled')", name="ck_users_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    issuer: Mapped[str] = mapped_column(String(512), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    token_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_name: Mapped[str] = mapped_column(String(160), nullable=False)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False, default="")
    services: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    service_area: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    business_hours: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    policies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    confirmed_facts: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_memberships_user_company"),
        CheckConstraint("role IN ('owner', 'admin', 'employee')", name="ck_memberships_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("length(event_type) BETWEEN 1 AND 100", name="ck_audit_events_event_type_length"),
        CheckConstraint("target_type IS NULL OR length(target_type) BETWEEN 1 AND 100", name="ck_audit_events_target_type_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    details: Mapped[dict[str, str | int | bool | None]] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class Invitation(Base):
    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'employee')", name="ck_invitations_role"),
        CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL",
            name="ck_invitations_not_accepted_and_revoked",
        ),
        CheckConstraint(
            "(accepted_at IS NULL) = (accepted_by_user_id IS NULL)",
            name="ck_invitations_acceptance_actor_consistency",
        ),
        CheckConstraint("invited_email = lower(invited_email)", name="ck_invitations_email_lowercase"),
        CheckConstraint("length(token_hash) = 64", name="ck_invitations_token_hash_length"),
        UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    invited_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    invited_email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class PiInvitation(Base):
    """Single-use company invitation bound to a server-verified Pi UID."""

    __tablename__ = "pi_invitations"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'employee')", name="ck_pi_invitations_role"),
        CheckConstraint("length(pi_uid) BETWEEN 1 AND 255", name="ck_pi_invitations_uid_length"),
        CheckConstraint("length(token_hash) = 64", name="ck_pi_invitations_token_hash_length"),
        CheckConstraint(
            "(accepted_at IS NULL) = (accepted_by_user_id IS NULL)",
            name="ck_pi_invitations_acceptance_actor_consistency",
        ),
        CheckConstraint("accepted_at IS NULL OR revoked_at IS NULL", name="ck_pi_invitations_not_accepted_and_revoked"),
        UniqueConstraint("token_hash", name="uq_pi_invitations_token_hash"),
        Index("ix_pi_invitations_company_uid", "company_id", "pi_uid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True)
    invited_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    pi_uid: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class OperatorAuditEvent(Base):
    __tablename__ = "operator_audit_events"
    __table_args__ = (
        CheckConstraint("action IN ('account.disabled', 'account.enabled')", name="ck_operator_audit_action"),
        CheckConstraint("reason_code IN ('security_review', 'user_request', 'policy_violation', 'account_recovery', 'other')", name="ck_operator_audit_reason_code"),
        CheckConstraint("length(reason) <= 500", name="ck_operator_audit_reason_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    actor_db_role: Mapped[str] = mapped_column(String(63), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(16), nullable=False)
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)



class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="ck_knowledge_documents_title"),
        CheckConstraint("source_type IN ('manual_text', 'file_upload')", name="ck_knowledge_documents_source_type"),
        CheckConstraint("status IN ('active', 'archived')", name="ck_knowledge_documents_status"),
        CheckConstraint(
            "(status = 'active' AND archived_at IS NULL AND archived_by_user_id IS NULL) "
            "OR (status = 'archived' AND archived_at IS NOT NULL AND archived_by_user_id IS NOT NULL)",
            name="ck_knowledge_documents_archive_metadata",
        ),
        CheckConstraint("current_version_number > 0", name="ck_knowledge_documents_current_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual_text")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    current_version_number: Mapped[int] = mapped_column(nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )


class KnowledgeDocumentVersion(Base):
    __tablename__ = "knowledge_document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version_number", name="uq_knowledge_document_versions_document_number"),
        CheckConstraint("version_number > 0", name="ck_knowledge_document_versions_number"),
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="ck_knowledge_document_versions_title"),
        CheckConstraint("source_type IN ('manual_text', 'file_upload')", name="ck_knowledge_document_versions_source_type"),
        CheckConstraint("length(content_text) <= 100000 OR content_text IS NULL", name="ck_knowledge_document_versions_content_length"),
        CheckConstraint("length(content_sha256) = 64 OR content_sha256 IS NULL", name="ck_knowledge_document_versions_hash_length"),
        CheckConstraint(
            "(source_type = 'manual_text' AND original_filename IS NULL AND media_type IS NULL "
            "AND file_size_bytes IS NULL AND file_sha256 IS NULL) OR "
            "(source_type = 'file_upload' AND original_filename IS NOT NULL AND media_type IS NOT NULL "
            "AND file_size_bytes BETWEEN 1 AND 10485760 AND length(file_sha256) = 64)",
            name="ck_knowledge_document_versions_file_metadata",
        ),
        Index("ix_knowledge_document_versions_company_document", "company_id", "document_id", "version_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual_text")
    language: Mapped[str] = mapped_column(String(20), nullable=False, default="und")
    content_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    change_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    media_type: Mapped[str | None] = mapped_column(String(127), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)


class KnowledgeDocumentFile(Base):
    __tablename__ = "knowledge_document_files"
    __table_args__ = (
        UniqueConstraint("document_id", "version_number", name="uq_knowledge_document_files_document_version"),
        ForeignKeyConstraint(
            ["document_id", "version_number"],
            ["knowledge_document_versions.document_id", "knowledge_document_versions.version_number"],
            ondelete="RESTRICT",
            name="fk_knowledge_document_files_version",
        ),
        CheckConstraint("length(content) <= 10485760", name="ck_knowledge_document_files_size"),
        Index("ix_knowledge_document_files_company_document", "company_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("knowledge_documents.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "version_number", "chunk_index", name="uq_knowledge_chunks_document_version_index"),
        ForeignKeyConstraint(
            ["document_id", "version_number"],
            ["knowledge_document_versions.document_id", "knowledge_document_versions.version_number"],
            ondelete="RESTRICT",
            name="fk_knowledge_chunks_document_version",
        ),
        CheckConstraint("version_number > 0", name="ck_knowledge_chunks_version_number"),
        CheckConstraint("chunk_index >= 0", name="ck_knowledge_chunks_index"),
        CheckConstraint("length(content) BETWEEN 1 AND 12000", name="ck_knowledge_chunks_content"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(nullable=False, default=1)
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False, default="und")
    embedding: Mapped[list[float]] = mapped_column(
        Vector(1536).with_variant(JSON(), "sqlite"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ConversationThread(Base):
    __tablename__ = "conversation_threads"
    __table_args__ = (
        UniqueConstraint("id", "company_id", name="uq_conversation_threads_id_company"),
        CheckConstraint("length(title) BETWEEN 1 AND 120", name="ck_conversation_threads_title"),
        CheckConstraint("expires_at > created_at", name="ck_conversation_threads_expiry"),
        Index("ix_conversation_threads_company_expiry", "company_id", "expires_at"),
        Index("ix_conversation_threads_creator_created", "created_by_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False, default="Customer conversation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["thread_id", "company_id"],
            ["conversation_threads.id", "conversation_threads.company_id"],
            ondelete="RESTRICT",
            name="fk_conversation_messages_thread_company",
        ),
        UniqueConstraint("thread_id", "sequence_number", name="uq_conversation_messages_thread_sequence"),
        CheckConstraint("sender_type IN ('customer', 'assistant', 'operator')", name="ck_conversation_messages_sender"),
        CheckConstraint("sequence_number > 0", name="ck_conversation_messages_sequence"),
        CheckConstraint("length(content) BETWEEN 1 AND 40000", name="ck_conversation_messages_content"),
        Index("ix_conversation_messages_company_thread_sequence", "company_id", "thread_id", "sequence_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    sender_type: Mapped[str] = mapped_column(String(16), nullable=False)
    sequence_number: Mapped[int] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ConversationSummary(Base):
    __tablename__ = "conversation_summaries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "company_id"],
            ["conversation_threads.id", "conversation_threads.company_id"],
            ondelete="RESTRICT",
            name="fk_conversation_summaries_thread_company",
        ),
        CheckConstraint("length(summary_text) BETWEEN 1 AND 4000", name="ck_conversation_summaries_text"),
        CheckConstraint("source_through_sequence > 0", name="ck_conversation_summaries_source_sequence"),
        CheckConstraint("status IN ('pending_review', 'approved', 'rejected')", name="ck_conversation_summaries_status"),
        CheckConstraint("expires_at > created_at", name="ck_conversation_summaries_expiry"),
        UniqueConstraint("conversation_id", "source_through_sequence", name="uq_conversation_summaries_thread_sequence"),
        Index("ix_conversation_summaries_company_status", "company_id", "status", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_message_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_through_sequence: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_review")
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BusinessMemoryFact(Base):
    __tablename__ = "business_memory_facts"
    __table_args__ = (
        UniqueConstraint("id", "company_id", name="uq_business_memory_facts_id_company"),
        ForeignKeyConstraint(
            ["supersedes_fact_id", "company_id"],
            ["business_memory_facts.id", "business_memory_facts.company_id"],
            ondelete="CASCADE",
            name="fk_business_memory_facts_supersedes_company",
        ),
        CheckConstraint("length(fact_text) BETWEEN 1 AND 2000", name="ck_business_memory_facts_text"),
        CheckConstraint("category IN ('service', 'pricing', 'hours', 'policy', 'contact', 'operations', 'other')", name="ck_business_memory_facts_category"),
        CheckConstraint("length(scope) BETWEEN 1 AND 120", name="ck_business_memory_facts_scope"),
        CheckConstraint("status IN ('pending_review', 'approved', 'rejected', 'superseded')", name="ck_business_memory_facts_status"),
        CheckConstraint("source_type IN ('conversation', 'manual')", name="ck_business_memory_facts_source_type"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_business_memory_facts_confidence"),
        CheckConstraint("expires_at > created_at", name="ck_business_memory_facts_expiry"),
        CheckConstraint("valid_until IS NULL OR valid_until > valid_from", name="ck_business_memory_facts_validity"),
        CheckConstraint("supersedes_fact_id IS NULL OR supersedes_fact_id <> id", name="ck_business_memory_facts_not_self_superseding"),
        CheckConstraint("(source_type = 'conversation' AND source_conversation_id IS NOT NULL) OR (source_type = 'manual' AND source_conversation_id IS NULL)", name="ck_business_memory_facts_source"),
        Index("ix_business_memory_facts_company_status", "company_id", "status", "expires_at"),
        Index("ix_business_memory_facts_source_conversation", "source_conversation_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    fact_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    scope: Mapped[str] = mapped_column(String(120), nullable=False, default="company")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_review")
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_conversation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("conversation_threads.id", ondelete="RESTRICT"), nullable=True)
    source_message_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.8)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supersedes_fact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DecisionRun(Base):
    """Tenant-scoped, time-limited audit record for an advisory decision plan."""

    __tablename__ = "decision_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected', 'needs_info')",
            name="ck_decision_runs_status",
        ),
        CheckConstraint(
            "task_type IN ('complaint', 'inquiry', 'order', 'document', 'employee_issue', 'appointment', 'other')",
            name="ck_decision_runs_task_type",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_decision_runs_confidence"),
        CheckConstraint("length(procedure_code) BETWEEN 1 AND 120", name="ck_decision_runs_procedure"),
        CheckConstraint("operator_decision IS NULL OR length(operator_decision) <= 1000", name="ck_decision_runs_operator_decision"),
        CheckConstraint("expires_at > created_at", name="ck_decision_runs_expiry"),
        Index("ix_decision_runs_company_status_created", "company_id", "status", "created_at"),
        Index("ix_decision_runs_creator_created", "created_by_user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    procedure_code: Mapped[str] = mapped_column(String(120), nullable=False)
    plan_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    quality_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_review")
    operator_decision: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)



class IntegrationConnection(Base):
    __tablename__ = "integration_connections"
    __table_args__ = (
        UniqueConstraint("id", "company_id", name="uq_integration_connections_id_company"),
        UniqueConstraint("company_id", "provider", "provider_account_id", name="uq_integration_connections_company_provider_account"),
        CheckConstraint("provider IN ('google', 'microsoft')", name="ck_integration_connections_provider"),
        CheckConstraint("status IN ('connected', 'disconnected', 'error')", name="ck_integration_connections_status"),
        Index("ix_integration_connections_company_status", "company_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(320), nullable=False)
    granted_scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="connected")
    authorized_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationCredential(Base):
    __tablename__ = "integration_credentials"
    __table_args__ = (
        ForeignKeyConstraint(
            ["connection_id", "company_id"],
            ["integration_connections.id", "integration_connections.company_id"],
            ondelete="CASCADE",
            name="fk_integration_credentials_connection_company",
        ),
        CheckConstraint("key_version = 'v1'", name="ck_integration_credentials_key_version"),
    )

    connection_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    encrypted_access_token: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    encrypted_refresh_token: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    key_version: Mapped[str] = mapped_column(String(8), nullable=False, default="v1")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class IntegrationOAuthTransaction(Base):
    __tablename__ = "integration_oauth_transactions"
    __table_args__ = (
        UniqueConstraint("state_hash", name="uq_integration_oauth_transactions_state_hash"),
        CheckConstraint("provider IN ('google', 'microsoft')", name="ck_integration_oauth_transactions_provider"),
        CheckConstraint("length(state_hash) = 64", name="ck_integration_oauth_transactions_state_hash"),
        CheckConstraint("expires_at > created_at", name="ck_integration_oauth_transactions_expiry"),
        CheckConstraint("consumed_at IS NULL OR consumed_at >= created_at", name="ck_integration_oauth_transactions_consumed"),
        Index("ix_integration_oauth_transactions_expiry", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    encrypted_code_verifier: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    redirect_uri: Mapped[str] = mapped_column(String(1000), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)



class PiIdentityLink(Base):
    """Single-use Pi identity link intent, bound to one authenticated VANDAL user."""

    __tablename__ = "pi_identity_links"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_pi_identity_links_token_hash"),
        CheckConstraint("length(token_hash) = 64", name="ck_pi_identity_links_token_hash"),
        CheckConstraint("pi_uid IS NULL OR length(pi_uid) BETWEEN 1 AND 255", name="ck_pi_identity_links_pi_uid"),
        CheckConstraint(
            "(pi_uid IS NULL AND linked_at IS NULL) OR (pi_uid IS NOT NULL AND linked_at IS NOT NULL AND consumed_at IS NOT NULL)",
            name="ck_pi_identity_links_link_state",
        ),
        Index(
            "uq_pi_identity_links_one_pending_per_user",
            "user_id",
            unique=True,
            postgresql_where=__import__("sqlalchemy").text("pi_uid IS NULL"),
            sqlite_where=__import__("sqlalchemy").text("pi_uid IS NULL"),
        ),
        Index(
            "uq_pi_identity_links_one_link_per_user",
            "user_id",
            unique=True,
            postgresql_where=__import__("sqlalchemy").text("pi_uid IS NOT NULL"),
            sqlite_where=__import__("sqlalchemy").text("pi_uid IS NOT NULL"),
        ),
        Index(
            "uq_pi_identity_links_pi_uid",
            "pi_uid",
            unique=True,
            postgresql_where=__import__("sqlalchemy").text("pi_uid IS NOT NULL"),
            sqlite_where=__import__("sqlalchemy").text("pi_uid IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    pi_uid: Mapped[str | None] = mapped_column(String(255), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class PiIdentityLinkAuditEvent(Base):
    """Append-only audit record for Pi identity-link outcomes."""

    __tablename__ = "pi_identity_link_audit_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('pi.identity.linked', 'pi.identity.link_failed')", name="ck_pi_identity_link_audit_event_type"),
        CheckConstraint("outcome IN ('success', 'failure')", name="ck_pi_identity_link_audit_outcome"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    details: Mapped[dict[str, str | int | bool | None]] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
