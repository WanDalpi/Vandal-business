import pytest

from app.routers.profile import public_config


def _set_valid_public_oidc(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER", "https://tenant.example.test/")
    monkeypatch.setenv("OIDC_JWKS_URL", "https://tenant.example.test/.well-known/jwks.json")
    monkeypatch.setenv("OIDC_AUDIENCE", "https://api.example.test")
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "approved-spa-client")
    monkeypatch.setenv("OIDC_ALLOWED_CLIENT_IDS", "approved-spa-client,another-approved-client")


def test_public_config_exposes_only_allowlisted_https_oidc_values(monkeypatch):
    _set_valid_public_oidc(monkeypatch)
    monkeypatch.delenv("PI_APP_LIVE_AI_ENABLED", raising=False)

    payload = public_config()

    assert payload == {
        "issuer": "https://tenant.example.test",
        "domain": "tenant.example.test",
        "audience": "https://api.example.test",
        "client_id": "approved-spa-client",
        "auth_configured": True,
        "pi_live_ai_enabled": False,
    }


def test_public_config_fails_closed_for_unapproved_client(monkeypatch):
    _set_valid_public_oidc(monkeypatch)
    monkeypatch.setenv("VANDAL_PUBLIC_CLIENT_ID", "unapproved-client")

    payload = public_config()

    assert payload["auth_configured"] is False
    assert payload["audience"] == ""
    assert payload["client_id"] == ""


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("OIDC_ISSUER", "http://tenant.example.test/"),
        ("OIDC_JWKS_URL", "http://tenant.example.test/jwks.json"),
        ("OIDC_JWKS_URL", "https://user:pass@tenant.example.test/jwks.json"),
        ("OIDC_JWKS_URL", "https://tenant.example.test/jwks.json?token=secret"),
    ],
)
def test_public_config_fails_closed_for_invalid_oidc_urls(monkeypatch, variable, value):
    _set_valid_public_oidc(monkeypatch)
    monkeypatch.setenv(variable, value)

    payload = public_config()

    assert payload["auth_configured"] is False
    assert payload["audience"] == ""
    assert payload["client_id"] == ""


def test_pi_live_ai_flag_remains_explicit_opt_in(monkeypatch):
    _set_valid_public_oidc(monkeypatch)
    monkeypatch.delenv("PI_APP_LIVE_AI_ENABLED", raising=False)
    assert public_config()["pi_live_ai_enabled"] is False

    monkeypatch.setenv("PI_APP_LIVE_AI_ENABLED", "true")
    assert public_config()["pi_live_ai_enabled"] is True

    monkeypatch.setenv("PI_APP_LIVE_AI_ENABLED", "yes")
    assert public_config()["pi_live_ai_enabled"] is False
