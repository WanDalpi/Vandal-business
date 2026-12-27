"""Opt-in live contract test for the OpenAI SDK used by VANDAL.

Enable with VANDAL_RUN_LIVE_OPENAI_TESTS=1 and OPENAI_API_KEY set.
This only creates an unsent draft and a tiny embedding; it never sends a message.
"""
import os

import pytest


pytestmark = pytest.mark.skipif(
    os.getenv("VANDAL_RUN_LIVE_OPENAI_TESTS") != "1"
    or not os.getenv("OPENAI_API_KEY"),
    reason="Live OpenAI contract test is opt-in and requires OPENAI_API_KEY.",
)


def test_live_responses_structured_output_and_embeddings_dimensions():
    from app.agent.employee import create_employee_draft
    from app.services.knowledge import EMBEDDING_DIMENSIONS, embed_texts

    draft = create_employee_draft(
        customer_message="Hello, could you tell me whether you are open tomorrow?",
        customer_language="en",
        reply_language="en",
        operator_language="en",
    )
    assert isinstance(draft.suggested_reply, str)
    assert draft.suggested_reply.strip()
    assert isinstance(draft.missing_information, list)
    assert isinstance(draft.risk_flags, list)

    vectors = embed_texts(["VANDAL OpenAI SDK live contract check."])
    assert len(vectors) == 1
    assert len(vectors[0]) == EMBEDDING_DIMENSIONS == 1536
    assert all(isinstance(value, (int, float)) for value in vectors[0])
