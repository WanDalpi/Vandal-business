from sqlalchemy.exc import OperationalError

from app.security.authorization import _safe_driver_error_message


def test_safe_driver_error_message_redacts_connection_credentials():
    original = Exception(
        "connection failed for postgresql://vandal_app:topsecret@db.example/neondb "
        "password=anothersecret"
    )
    error = OperationalError("SELECT 1", {}, original)

    message = _safe_driver_error_message(error)

    assert "topsecret" not in message
    assert "anothersecret" not in message
    assert "postgresql://[REDACTED]@db.example/neondb" in message
    assert "password=[REDACTED]" in message
