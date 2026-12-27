"""Authenticated encryption for delegated provider credentials.

The encryption key is supplied out-of-band by the deployment environment.
There is deliberately no plaintext or development fallback.
"""
import os

from cryptography.fernet import Fernet, InvalidToken


class IntegrationEncryptionUnavailable(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = os.getenv("INTEGRATION_TOKEN_ENCRYPTION_KEY", "").strip()
    if not key:
        raise IntegrationEncryptionUnavailable("Integration credential encryption is not configured.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise IntegrationEncryptionUnavailable("Integration credential encryption is not configured.") from None


def encryption_is_configured() -> bool:
    try:
        _fernet()
    except IntegrationEncryptionUnavailable:
        return False
    return True


def encrypt_secret(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise ValueError("A non-empty secret is required.")
    return _fernet().encrypt(value.encode("utf-8"))


def decrypt_secret(value: bytes) -> str:
    try:
        return _fernet().decrypt(value).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, TypeError):
        raise IntegrationEncryptionUnavailable("Integration credential could not be decrypted.") from None
