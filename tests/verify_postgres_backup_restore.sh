#!/usr/bin/env bash
set -Eeuo pipefail

: "${PG_ADMIN_URL:?PG_ADMIN_URL is required}"
: "${RESTORE_DATABASE_URL:?RESTORE_DATABASE_URL is required}"
: "${RUNNER_TEMP:=/tmp}"

dump_file="$RUNNER_TEMP/vandal-postgres-backup.dump"
globals_file="$RUNNER_TEMP/vandal-postgres-globals.sql"
restore_db="vandal_restore_test"

cleanup() {
  psql "$PG_ADMIN_URL" -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS $restore_db WITH (FORCE)" >/dev/null 2>&1 || true
  rm -f "$dump_file" "$globals_file"
}
trap cleanup EXIT

# Add synthetic tenant data after the application test suite has completed.
# This data is disposable and never contains a real user or customer record.
psql "$PG_ADMIN_URL" -v ON_ERROR_STOP=1 <<'SQL'
INSERT INTO users (
    id, issuer, subject, email, display_name, status, created_at, updated_at
) VALUES (
    '00000000-0000-4000-8000-000000000001',
    'https://backup-restore.invalid/',
    'backup-restore-smoke',
    'backup-restore@example.invalid',
    'Backup Restore Smoke',
    'active',
    now(),
    now()
);

INSERT INTO companies (
    id, company_name, industry, description, services, service_area,
    business_hours, policies, confirmed_facts, created_at
) VALUES (
    '00000000-0000-4000-8000-000000000002',
    'Backup Restore Smoke GmbH',
    'test',
    'Disposable backup/restore fixture',
    '[]'::json,
    '',
    '',
    '[]'::json,
    '{}'::json,
    now()
);

INSERT INTO memberships (
    id, user_id, company_id, role, is_active, created_at
) VALUES (
    '00000000-0000-4000-8000-000000000003',
    '00000000-0000-4000-8000-000000000001',
    '00000000-0000-4000-8000-000000000002',
    'owner',
    true,
    now()
);

INSERT INTO audit_events (
    id, company_id, actor_user_id, event_type, target_type, target_id,
    details, occurred_at
) VALUES (
    '00000000-0000-4000-8000-000000000004',
    '00000000-0000-4000-8000-000000000002',
    '00000000-0000-4000-8000-000000000001',
    'backup.restore.smoke',
    'company',
    '00000000-0000-4000-8000-000000000002',
    '{"fixture":"synthetic"}'::json,
    now()
);
SQL

# Preserve both the database archive and the cluster-level role definitions.
docker run --rm --network host \
  -e PG_ADMIN_URL="$PG_ADMIN_URL" \
  -v "$RUNNER_TEMP:/backup" \
  postgres:16-alpine sh -ec '
    pg_dump --format=custom --file=/backup/vandal-postgres-backup.dump "$PG_ADMIN_URL"
    pg_dumpall --globals-only --dbname="$PG_ADMIN_URL" > /backup/vandal-postgres-globals.sql
  '

for role in vandal_app vandal_migrator vandal_operator vandal_bootstrap; do
  if ! grep -Eq "^CREATE ROLE $role;" "$globals_file"; then
    echo "Global backup is missing required role: $role" >&2
    exit 1
  fi
done

# Restore into a new disposable database in the same isolated CI cluster.
psql "$PG_ADMIN_URL" -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS $restore_db WITH (FORCE)"
psql "$PG_ADMIN_URL" -v ON_ERROR_STOP=1 \
  -c "CREATE DATABASE $restore_db"
docker run --rm --network host \
  -e RESTORE_DATABASE_URL="$RESTORE_DATABASE_URL" \
  -v "$RUNNER_TEMP:/backup" \
  postgres:16-alpine \
  pg_restore --exit-on-error --dbname="$RESTORE_DATABASE_URL" /backup/vandal-postgres-backup.dump

assert_sql() {
  local expected="$1"
  local query="$2"
  local actual
  actual="$(psql "$RESTORE_DATABASE_URL" -v ON_ERROR_STOP=1 -Atqc "$query")"
  if [[ "$actual" != "$expected" ]]; then
    echo "PostgreSQL restore assertion failed; expected '$expected', got '$actual'." >&2
    exit 1
  fi
}

assert_sql "0013_convo_retention_purge" \
  "SELECT version_num FROM alembic_version"
assert_sql "1" \
  "SELECT count(*) FROM users WHERE id = '00000000-0000-4000-8000-000000000001'"
assert_sql "1" \
  "SELECT count(*) FROM companies WHERE id = '00000000-0000-4000-8000-000000000002'"
assert_sql "1" \
  "SELECT count(*) FROM memberships WHERE id = '00000000-0000-4000-8000-000000000003'"
assert_sql "1" \
  "SELECT count(*) FROM audit_events WHERE id = '00000000-0000-4000-8000-000000000004'"
assert_sql "1" \
  "SELECT count(*) FROM pg_extension WHERE extname = 'vector'"

# Verify that tenant tables retain both RLS and FORCE RLS after restoration.
assert_sql "11" "
SELECT count(*)
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname = ANY (ARRAY[
    'users', 'companies', 'memberships', 'audit_events',
    'knowledge_documents', 'knowledge_chunks', 'knowledge_document_versions',
    'conversation_threads', 'conversation_messages', 'conversation_summaries',
    'business_memory_facts'
  ])
  AND c.relrowsecurity IS TRUE
  AND c.relforcerowsecurity IS TRUE
"

# SECURITY DEFINER ownership, safe search_path and least-privilege role
# attributes must survive a restore; do not restore these functions as postgres.
assert_sql "2" "
SELECT count(*)
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
JOIN pg_roles r ON r.oid = p.proowner
WHERE n.nspname = 'public'
  AND p.proname IN ('delete_conversation', 'purge_expired_conversations')
  AND p.prosecdef IS TRUE
  AND p.proconfig @> ARRAY['search_path=pg_catalog']
  AND r.rolname = 'vandal_migrator'
  AND r.rolsuper IS FALSE
  AND r.rolbypassrls IS FALSE
"

# The restored runtime role must not gain direct deletion rights.
assert_sql "f" "
SELECT
  has_table_privilege('vandal_app', 'conversation_threads', 'DELETE')
  OR has_table_privilege('vandal_app', 'conversation_messages', 'DELETE')
  OR has_table_privilege('vandal_app', 'conversation_summaries', 'DELETE')
  OR has_table_privilege('vandal_app', 'business_memory_facts', 'DELETE')
"

echo "PostgreSQL custom backup, globals export and isolated restore verified."
