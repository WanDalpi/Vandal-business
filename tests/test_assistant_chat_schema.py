from app.db.models import AssistantChatMessage, AssistantChatThread, Base, ConversationMessage, ConversationThread


def test_assistant_chat_history_uses_separate_tables():
    assert AssistantChatThread.__tablename__ == "assistant_chat_threads"
    assert AssistantChatMessage.__tablename__ == "assistant_chat_messages"
    assert AssistantChatThread.__tablename__ != ConversationThread.__tablename__
    assert AssistantChatMessage.__tablename__ != ConversationMessage.__tablename__


def test_assistant_chat_thread_has_tenant_and_concurrency_fields():
    columns = AssistantChatThread.__table__.columns
    assert {"id", "company_id", "created_by_user_id", "last_sequence", "expires_at"} <= set(columns.keys())
    assert columns["company_id"].nullable is False
    assert columns["created_by_user_id"].nullable is False
    assert columns["last_sequence"].nullable is False
    assert any(
        constraint.name == "uq_assistant_chat_threads_id_company"
        for constraint in AssistantChatThread.__table__.constraints
    )


def test_assistant_chat_messages_are_user_visible_only_and_tenant_bound():
    columns = AssistantChatMessage.__table__.columns
    assert {"company_id", "thread_id", "actor_user_id", "role", "sequence_number", "content", "metadata"} <= set(columns.keys())
    assert columns["actor_user_id"].nullable is False
    assert columns["company_id"].nullable is False
    assert any(
        constraint.name == "fk_assistant_chat_messages_thread_company"
        for constraint in AssistantChatMessage.__table__.constraints
    )
    role_check = next(
        constraint for constraint in AssistantChatMessage.__table__.constraints
        if constraint.name == "ck_assistant_chat_messages_role"
    )
    assert "user" in str(role_check.sqltext)
    assert "assistant" in str(role_check.sqltext)


def test_assistant_chat_models_are_registered_in_shared_metadata():
    assert "assistant_chat_threads" in Base.metadata.tables
    assert "assistant_chat_messages" in Base.metadata.tables
