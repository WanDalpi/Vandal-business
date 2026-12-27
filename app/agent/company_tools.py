"""Build a company-scoped broker from server-owned integration connections."""
from __future__ import annotations

from collections import Counter
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tool_broker import (
    ToolBroker,
    ToolBrokerError,
    ToolInvocation,
    available_capabilities,
)
from app.db.models import IntegrationConnection, User
from app.routers.integrations import search_connected_application_data
from app.security.authorization import require_company_permission, restore_authenticated_user_context


def create_company_tool_broker(
    *,
    db: Session,
    current_user: User,
    company_id: UUID,
) -> ToolBroker:
    """Create tools only from one unambiguous, connected account per provider.

    The model never chooses a connection ID. The server binds each provider to
    its single connected account and rechecks authorization when executing.
    """
    company, _membership = require_company_permission(
        db=db,
        user=current_user,
        company_id=company_id,
        permission="integration:data:read",
    )
    connections = db.scalars(
        select(IntegrationConnection).where(
            IntegrationConnection.company_id == company.id,
            IntegrationConnection.status == "connected",
        )
    ).all()

    counts = Counter(connection.provider for connection in connections)
    unique_connections = [
        connection for connection in connections
        if counts[connection.provider] == 1
    ]
    connection_ids = {
        connection.provider: connection.id
        for connection in unique_connections
    }
    capabilities = available_capabilities([
        {
            "provider": connection.provider,
            "status": connection.status,
            "granted_scopes": connection.granted_scopes or [],
        }
        for connection in unique_connections
    ])

    async def execute(invocation: ToolInvocation):
        connection_id = connection_ids.get(invocation.provider)
        if connection_id is None:
            raise ToolBrokerError("No unambiguous connected account is available.")

        # The caller may have committed between planning and execution.
        # Re-establish identity and company context, then revalidate permission.
        restore_authenticated_user_context(db, current_user)
        company, _membership = require_company_permission(
            db=db,
            user=current_user,
            company_id=company_id,
            permission="integration:data:read",
        )
        return await search_connected_application_data(
            company_id=company.id,
            connection_id=connection_id,
            kind=invocation.kind,
            q=invocation.query,
            limit=invocation.limit,
            current_user=current_user,
            db=db,
        )

    return ToolBroker(
        capabilities=capabilities,
        executor=execute,
        max_calls=3,
    )
