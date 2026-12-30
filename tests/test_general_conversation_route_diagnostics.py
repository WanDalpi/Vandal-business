import logging

from app.routers.general_conversation import _log_conversation_failure


class ProviderError(Exception):
    status_code = 401
    code = "invalid_api_key"
    request_id = "req_safe_test"


def test_conversation_failure_logs_safe_provider_metadata_without_exception_text(caplog):
    try:
        raise ProviderError("sensitive provider response and request content")
    except ProviderError as provider_error:
        failure = RuntimeError("private wrapper details")
        failure.__cause__ = provider_error

    with caplog.at_level(logging.WARNING):
        _log_conversation_failure("conversation_request", failure)

    assert "conversation_request" in caplog.text
    assert "ProviderError" in caplog.text
    assert "401" in caplog.text
    assert "invalid_api_key" in caplog.text
    assert "req_safe_test" in caplog.text
    assert "sensitive provider response" not in caplog.text
    assert "private wrapper details" not in caplog.text
