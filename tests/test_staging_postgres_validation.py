from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from scripts import verify_staging_infrastructure as validation


def test_database_error_diagnostic_redacts_uri_credentials():
    original = RuntimeError(
        "could not connect to postgresql://admin:topsecret@db.example.test/app "
        "password=anothersecret"
    )
    error = OperationalError("SELECT 1", {}, original)

    diagnostic = validation._safe_database_error(error)

    assert "topsecret" not in diagnostic
    assert "anothersecret" not in diagnostic
    assert "[REDACTED]@" in diagnostic
    assert "password=[REDACTED]" in diagnostic
    assert "SQLSTATE=unavailable" in diagnostic


def test_staging_postgres_uses_system_ca_bundle_and_keeps_verify_full(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED", "true")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://user:secret@db.example.test/app?sslmode=verify-full",
    )
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "postgresql+psycopg://migrator:secret@db.example.test/app?sslmode=verify-full")
    monkeypatch.setenv("REDIS_URL", "rediss://cache.example.test:6379/0")
    monkeypatch.setenv("STAGING_NEON_PROJECT_ID", "purple-shape-35373626")
    monkeypatch.setenv("STAGING_NEON_BRANCH_ID", "br-young-violet-bgmk58n1")
    monkeypatch.setenv("STAGING_DATABASE_HOST", "db.example.test")
    monkeypatch.setenv("STAGING_REDIS_HOST", "cache.example.test")
    captured = {"engines": []}

    class FakeConnection:
        def __init__(self):
            self.connection = SimpleNamespace(
                driver_connection=SimpleNamespace(
                    pgconn=SimpleNamespace(ssl_in_use=True)
                )
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, statement):
            self.statement = str(statement)
            return self

        def one(self):
            if "current_setting('neon.project_id'" in self.statement:
                return SimpleNamespace(
                    project_id="purple-shape-35373626",
                    branch_id="br-young-violet-bgmk58n1",
                )
            if "FROM pg_roles AS r" in self.statement:
                return SimpleNamespace(has_privileged_role=False, owns_application_tables=False)
            if "FROM pg_roles r" in self.statement:
                return SimpleNamespace(
                    role_name="vandal_migrator",
                    has_privileged_attributes=False,
                    inherits_privileged_role=False,
                    has_schema_usage=True,
                    has_schema_create=True,
                )
            return SimpleNamespace()

    class FakeEngine:
        def connect(self):
            return FakeConnection()

        def dispose(self):
            captured["disposed_count"] = captured.get("disposed_count", 0) + 1

    def fake_create_engine(url, **kwargs):
        captured["engines"].append({"url": url, **kwargs})
        return FakeEngine()

    monkeypatch.setattr(validation, "create_engine", fake_create_engine)
    monkeypatch.setattr(validation, "verify_upstash_redis", lambda *args: None)

    assert validation.main() == 0

    assert len(captured["engines"]) == 2
    assert all(
        engine["connect_args"]["sslrootcert"] == "/etc/ssl/certs/ca-certificates.crt"
        for engine in captured["engines"]
    )
    assert all(engine["connect_args"]["connect_timeout"] == 5 for engine in captured["engines"])
    assert all(
        engine["connect_args"]["ssl_min_protocol_version"] == "TLSv1.2"
        for engine in captured["engines"]
    )
    assert all(engine["url"].query["sslmode"] == "verify-full" for engine in captured["engines"])
    assert captured["disposed_count"] == 2


def test_database_runtime_role_rejects_bypassrls_or_privileged_membership():
    class FakeConnection:
        def execute(self, statement):
            return self

        def one(self):
            return SimpleNamespace(has_privileged_role=True, owns_application_tables=False)

    with pytest.raises(RuntimeError, match="least-privilege runtime role"):
        validation.verify_database_runtime_role(FakeConnection())


def test_database_runtime_role_rejects_application_table_owner():
    class FakeConnection:
        def execute(self, statement):
            return self

        def one(self):
            return SimpleNamespace(has_privileged_role=False, owns_application_tables=True)

    with pytest.raises(RuntimeError, match="least-privilege runtime role"):
        validation.verify_database_runtime_role(FakeConnection())


def test_database_error_diagnostic_does_not_expose_plain_password_assignment():
    original = RuntimeError("connection rejected; password: super-secret-value")
    error = OperationalError("SELECT 1", {}, original)

    diagnostic = validation._safe_database_error(error)

    assert "super-secret-value" not in diagnostic
    assert "password: [REDACTED]" in diagnostic



def test_client_postgres_tls_requires_an_encrypted_socket():
    connection = SimpleNamespace(
        connection=SimpleNamespace(
            driver_connection=SimpleNamespace(
                pgconn=SimpleNamespace(ssl_in_use=True)
            )
        )
    )
    assert validation.verify_client_postgres_tls(connection, "Test PostgreSQL") is None


def test_client_postgres_tls_rejects_an_unencrypted_socket():
    connection = SimpleNamespace(
        connection=SimpleNamespace(
            driver_connection=SimpleNamespace(
                pgconn=SimpleNamespace(ssl_in_use=False)
            )
        )
    )
    with pytest.raises(RuntimeError, match="ssl_in_use=False"):
        validation.verify_client_postgres_tls(connection, "Test PostgreSQL")

def test_database_migration_role_rejects_nested_privileged_membership():
    class FakeConnection:
        statement = ""

        def execute(self, statement):
            self.statement = str(statement)
            return self

        def one(self):
            assert "pg_has_role(current_user, member.oid, 'MEMBER')" in self.statement
            assert "pg_auth_members" not in self.statement
            return SimpleNamespace(
                role_name="vandal_migrator",
                has_privileged_attributes=False,
                inherits_privileged_role=True,
                has_schema_usage=True,
                has_schema_create=True,
            )

    with pytest.raises(RuntimeError, match="inherit a privileged role"):
        validation.verify_database_migration_role(FakeConnection())



@pytest.mark.parametrize(
    ("actual_project_id", "actual_branch_id"),
    [
        ("wrong-project", "br-young-violet-bgmk58n1"),
        ("purple-shape-35373626", "br-wrong-branch"),
    ],
)
def test_neon_identity_rejects_wrong_project_or_branch(actual_project_id, actual_branch_id):
    class FakeConnection:
        def execute(self, statement):
            return self

        def one(self):
            return SimpleNamespace(
                project_id=actual_project_id,
                branch_id=actual_branch_id,
            )

    with pytest.raises(RuntimeError, match="project/branch identity mismatch"):
        validation.verify_neon_identity(
            FakeConnection(),
            "purple-shape-35373626",
            "br-young-violet-bgmk58n1",
        )


def test_neon_identity_rejects_malformed_expected_ids():
    class FakeConnection:
        def execute(self, statement):
            raise AssertionError("Database must not be queried for malformed expected IDs.")

    with pytest.raises(ValueError, match="STAGING_NEON_PROJECT_ID"):
        validation.verify_neon_identity(FakeConnection(), "not valid", "br-young-violet-bgmk58n1")

    with pytest.raises(ValueError, match="STAGING_NEON_BRANCH_ID"):
        validation.verify_neon_identity(FakeConnection(), "purple-shape-35373626", "not-valid")



@pytest.mark.parametrize(
    "database_url,migration_url,redis_url,expected_db,expected_redis",
    [
        (
            "postgresql+psycopg://user:secret@production.example.test/app?sslmode=verify-full",
            "postgresql+psycopg://migrator:secret@db.example.test/app?sslmode=verify-full",
            "rediss://cache.example.test:6379/0",
            "db.example.test",
            "cache.example.test",
        ),
        (
            "postgresql+psycopg://user:secret@db.example.test/app?sslmode=verify-full",
            "postgresql+psycopg://migrator:secret@production.example.test/app?sslmode=verify-full",
            "rediss://cache.example.test:6379/0",
            "db.example.test",
            "cache.example.test",
        ),
        (
            "postgresql+psycopg://user:secret@db.example.test/app?sslmode=verify-full",
            "postgresql+psycopg://migrator:secret@db.example.test/app?sslmode=verify-full",
            "rediss://production.example.test:6379/0",
            "db.example.test",
            "cache.example.test",
        ),
    ],
)
def test_staging_resource_identity_rejects_unpinned_hosts(
    database_url, migration_url, redis_url, expected_db, expected_redis
):
    with pytest.raises(ValueError, match="does not match"):
        validation.verify_staging_resource_identity(
            database_url, migration_url, redis_url, expected_db, expected_redis
        )


def test_staging_resource_identity_accepts_exact_pinned_hosts():
    assert validation.verify_staging_resource_identity(
        "postgresql+psycopg://user:secret@DB.example.test./app?sslmode=verify-full",
        "postgresql+psycopg://migrator:secret@db.example.test/app?sslmode=verify-full",
        "rediss://default:token@CACHE.example.test:6379/0",
        "db.example.test",
        "cache.example.test",
    ) is None


def test_staging_resource_identity_rejects_url_in_host_pin():
    with pytest.raises(ValueError, match="hostnames only"):
        validation.verify_staging_resource_identity(
            "postgresql+psycopg://user:secret@db.example.test/app?sslmode=verify-full",
            "postgresql+psycopg://migrator:secret@db.example.test/app?sslmode=verify-full",
            "rediss://cache.example.test:6379/0",
            "https://db.example.test",
            "cache.example.test",
        )



def test_staging_verifier_requires_synthetic_only_attestation_before_connections(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED", raising=False)

    def unexpected_connection(*_args, **_kwargs):
        raise AssertionError("Database connections must not start before provenance attestation.")

    monkeypatch.setattr(validation, "create_engine", unexpected_connection)

    with pytest.raises(RuntimeError, match="provenance is not attested"):
        validation.main()


def test_staging_verifier_rejects_non_true_provenance_attestation(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED", "yes")

    def unexpected_connection(*_args, **_kwargs):
        raise AssertionError("Database connections must not start before provenance attestation.")

    monkeypatch.setattr(validation, "create_engine", unexpected_connection)

    with pytest.raises(RuntimeError, match="provenance is not attested"):
        validation.main()
