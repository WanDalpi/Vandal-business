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
        "pi_signin_client_id": "",
        "pi_signin_redirect_uri": "",
        "pi_sandbox": True,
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


def test_public_config_exposes_pi_signin_only_for_verified_https_app_host(monkeypatch):
    monkeypatch.setenv("PI_SIGNIN_CLIENT_ID", "public-pi-oauth-client")
    monkeypatch.setenv("PI_DOMAIN_VALIDATION_KEY", "synthetic-domain-verification-key")
    monkeypatch.setenv("PUBLIC_APP_URL", "https://vandal.example.test")
    monkeypatch.setenv("PI_SIGNIN_REDIRECT_URI", "https://vandal.example.test/signin/callback")
    payload = public_config()
    assert payload["pi_signin_client_id"] == "public-pi-oauth-client"
    assert payload["pi_signin_redirect_uri"] == "https://vandal.example.test/signin/callback"


@pytest.mark.parametrize(
    ("public_url", "redirect_uri"),
    [
        ("http://vandal.example.test", "https://vandal.example.test/signin/callback"),
        ("https://vandal.example.test", "http://vandal.example.test/signin/callback"),
        ("https://vandal.example.test", "https://attacker.example.test/signin/callback"),
        ("https://vandal.example.test", "https://vandal.example.test/other/callback"),
        ("https://vandal.example.test", "https://vandal.example.test/signin/callback?next=https://attacker.test"),
        ("https://vandal.example.test", "https://vandal.example.test:8443/signin/callback"),
    ],
)
def test_public_config_hides_pi_signin_for_untrusted_redirects(monkeypatch, public_url, redirect_uri):
    monkeypatch.setenv("PI_SIGNIN_CLIENT_ID", "public-pi-oauth-client")
    monkeypatch.setenv("PI_DOMAIN_VALIDATION_KEY", "synthetic-domain-verification-key")
    monkeypatch.setenv("PUBLIC_APP_URL", public_url)
    monkeypatch.setenv("PI_SIGNIN_REDIRECT_URI", redirect_uri)
    payload = public_config()
    assert payload["pi_signin_client_id"] == ""
    assert payload["pi_signin_redirect_uri"] == ""


def test_pi_sandbox_mode_is_explicit_and_defaults_to_sandbox(monkeypatch):
    monkeypatch.delenv("PI_APP_SANDBOX", raising=False)
    assert public_config()["pi_sandbox"] is True
    monkeypatch.setenv("PI_APP_SANDBOX", "false")
    assert public_config()["pi_sandbox"] is False
    monkeypatch.setenv("PI_APP_SANDBOX", "yes")
    assert public_config()["pi_sandbox"] is False


def test_public_config_keeps_pi_signin_disabled_until_domain_key_is_configured(monkeypatch):
    monkeypatch.setenv("PI_SIGNIN_CLIENT_ID", "public-pi-oauth-client")
    monkeypatch.setenv("PUBLIC_APP_URL", "https://vandal.example.test")
    monkeypatch.setenv("PI_SIGNIN_REDIRECT_URI", "https://vandal.example.test/signin/callback")
    monkeypatch.delenv("PI_DOMAIN_VALIDATION_KEY", raising=False)
    payload = public_config()
    assert payload["pi_signin_client_id"] == ""
    assert payload["pi_signin_redirect_uri"] == ""
