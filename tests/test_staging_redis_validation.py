import pytest

from scripts.verify_staging_infrastructure import verify_upstash_redis


def test_upstash_requires_provider_control_attestation(monkeypatch):
    from scripts import verify_staging_infrastructure as validation

    monkeypatch.setenv("APP_ENV", "staging")
    called = []
    monkeypatch.setattr(validation.Redis, "from_url", lambda *args, **kwargs: called.append(True))
    with pytest.raises(RuntimeError, match="controls are not attested"):
        verify_upstash_redis("rediss://default:token@redis.example.test:6379/0", "false")
    assert called == []


def test_upstash_live_check_uses_acl_compatible_eval_and_verified_tls(monkeypatch):
    from scripts import verify_staging_infrastructure as validation

    monkeypatch.setenv("APP_ENV", "staging")
    captured = {}

    class FakeRedis:
        def eval(self, script, numkeys):
            captured["eval"] = (script, numkeys)
            return 1

        def close(self):
            captured["closed"] = True

    def fake_from_url(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeRedis()

    monkeypatch.setattr(validation.Redis, "from_url", fake_from_url)
    verify_upstash_redis("rediss://default:token@redis.example.test:6379/0", "true")

    assert captured["eval"] == ("return 1", 0)
    assert captured["ssl_cert_reqs"] == "required"
    assert captured["ssl_check_hostname"] is True
    assert captured["socket_connect_timeout"] == 5
    assert captured["closed"] is True


def test_upstash_live_check_rejects_non_tls_url(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    with pytest.raises(ValueError, match="rediss://"):
        verify_upstash_redis("redis://redis.example.test:6379/0", "true")
