from app.security import oidc


def test_jwks_signing_keys_are_not_cached_indefinitely(monkeypatch):
    captured = {}

    class FakeJwksClient:
        def __init__(self, url, **kwargs):
            captured["url"] = url
            captured["kwargs"] = kwargs

    monkeypatch.setattr(oidc, "PyJWKClient", FakeJwksClient)
    oidc._jwks_client.cache_clear()
    try:
        oidc._jwks_client("https://issuer.example/.well-known/jwks.json")
    finally:
        oidc._jwks_client.cache_clear()

    assert captured["url"] == "https://issuer.example/.well-known/jwks.json"
    assert captured["kwargs"]["cache_keys"] is False
    assert captured["kwargs"]["cache_jwk_set"] is True
    assert captured["kwargs"]["lifespan"] == 300
    assert captured["kwargs"]["timeout"] == 5
