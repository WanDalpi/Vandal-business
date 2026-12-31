"""Static safety checks for the staging deployment boundary."""
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "render.yaml"
MIGRATIONS = ROOT / ".github" / "workflows" / "staging-database-migrations.yml"
INFRA = ROOT / ".github" / "workflows" / "staging-infrastructure-validation.yml"


def _render_environment_keys() -> set[str]:
    return set(
        re.findall(
            r"^\s+- key:\s*([A-Z][A-Z0-9_]*)\s*$",
            RENDER.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    )


def test_render_runtime_does_not_receive_privileged_database_credentials():
    keys = _render_environment_keys()

    assert {"DATABASE_URL", "REDIS_URL", "OIDC_ISSUER", "OIDC_AUDIENCE"} <= keys
    assert "MIGRATION_DATABASE_URL" not in keys
    assert "BOOTSTRAP_DATABASE_URL" not in keys
    assert "OPERATOR_DATABASE_URL" not in keys
    assert "RETENTION_DATABASE_URL" not in keys


def test_staging_migrations_require_explicit_synthetic_data_provenance():
    workflow = MIGRATIONS.read_text(encoding="utf-8")

    assert "STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED" in workflow
    assert "Require independent synthetic-only staging attestation" in workflow
    assert 'if [ "$STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED" != "true" ]; then' in workflow
    assert workflow.index("Require independent synthetic-only staging attestation") < workflow.index("Apply forward-only staging migrations")


def test_staging_infrastructure_validation_requires_synthetic_data_provenance():
    workflow = INFRA.read_text(encoding="utf-8")

    assert "STAGING_DATABASE_SYNTHETIC_ONLY_ATTESTED" in workflow
