#!/bin/bash
# Creates or updates SDIP's objects on the shared ClickHouse. Every statement
# can be repeated: users and profiles are created if missing and then set to
# the values below, so a changed password or limit is applied on the next run.
set -euo pipefail

# Escapes a value for a single-quoted ClickHouse string.
lit() { printf %s "$1" | sed -e 's/\\/\\\\/g' -e "s/'/\\\\'/g"; }
ch() { clickhouse client --host "$CH_HOST" --port "$CH_PORT" --user "$CH_ADMIN_USER" --password "$CH_ADMIN_PASSWORD" --multiquery "$@"; }

for i in $(seq 1 30); do
  ch --query "SELECT 1" >/dev/null 2>&1 && break
  [ "$i" = 30 ] && { echo "ClickHouse at $CH_HOST:$CH_PORT did not answer as $CH_ADMIN_USER" >&2; exit 1; }
  echo "Waiting for ClickHouse at $CH_HOST:$CH_PORT ($i/30)"; sleep 10
done

sql=""
for db in $SDIP_DATABASES; do sql+="CREATE DATABASE IF NOT EXISTS \`$db\`;"$'\n'; done
read_pw=$(lit "$READ_USER_PASSWORD"); nl_pw=$(lit "$NL_SQL_USER_PASSWORD")
# Settings the SDIP server applies to these users (its default profile sets
# join_use_nulls; nl_sql_profile as on that server).
sql+="
CREATE SETTINGS PROFILE IF NOT EXISTS sdip_read_profile;
ALTER SETTINGS PROFILE sdip_read_profile SETTINGS join_use_nulls = 1;
CREATE SETTINGS PROFILE IF NOT EXISTS sdip_nl_sql_profile;
ALTER SETTINGS PROFILE sdip_nl_sql_profile SETTINGS join_use_nulls = 1, readonly = 1,
  max_execution_time = 10, max_rows_to_read = 100000000, max_result_rows = 10000,
  result_overflow_mode = 'break', max_result_bytes = 50000000,
  max_memory_usage = 2000000000, max_threads = 8, max_concurrent_queries_for_user = 10;
CREATE USER IF NOT EXISTS \`$READ_USER\` IDENTIFIED WITH sha256_password BY '$read_pw';
ALTER USER \`$READ_USER\` IDENTIFIED WITH sha256_password BY '$read_pw'
  DEFAULT DATABASE \`$DEFAULT_DATABASE\` SETTINGS PROFILE 'sdip_read_profile';
CREATE USER IF NOT EXISTS \`$NL_SQL_USER\` IDENTIFIED WITH sha256_password BY '$nl_pw';
ALTER USER \`$NL_SQL_USER\` IDENTIFIED WITH sha256_password BY '$nl_pw'
  DEFAULT DATABASE \`$DEFAULT_DATABASE\` SETTINGS PROFILE 'sdip_nl_sql_profile';
REVOKE ALL ON *.* FROM \`$READ_USER\`, \`$NL_SQL_USER\`;
"
for db in $SDIP_DATABASES; do sql+="GRANT SHOW, SELECT ON \`$db\`.* TO \`$READ_USER\`, \`$NL_SQL_USER\`;"$'\n'; done
# SDIP's SQL functions. Functions are server-wide on ClickHouse; IF NOT EXISTS
# keeps an existing function of the same name.
sql+="CREATE FUNCTION IF NOT EXISTS random AS () -> rand();"

hint() {
  echo "SDIP setup failed as $CH_ADMIN_USER. If the error above is ACCESS_DENIED (Code: 497)," >&2
  echo "that user needs access management (CREATE USER, CREATE SETTINGS PROFILE, GRANT)," >&2
  echo "CREATE DATABASE and CREATE FUNCTION on the shared ClickHouse: ask its owners." >&2
  exit 1
}
# Sent on stdin so the passwords stay out of the process list.
ch <<<"$sql" || hint
ch --queries-file /setup/udfs.sql || hint
echo "SDIP setup done on $CH_HOST: databases $SDIP_DATABASES; users $READ_USER, $NL_SQL_USER (SHOW, SELECT on those databases only)"
# Synthetic silver.beneficiary_spine (seedSyntheticSpine): created if missing,
# filled only while empty.
if [ "${SEED_SYNTHETIC_SPINE:-false}" = true ]; then
  ch --queries-file /setup/synthetic_spine.sql || {
    echo "Seeding the synthetic silver.beneficiary_spine failed as $CH_ADMIN_USER. If the error above is" >&2
    echo "ACCESS_DENIED (Code: 497), that user needs CREATE TABLE and INSERT on silver.beneficiary_spine" >&2
    echo "(backbone-services/clickhouse values, users.sdip_setup.grants)." >&2
    exit 1
  }
  rows=$(ch --query "SELECT count() FROM silver.beneficiary_spine")
  echo "silver.beneficiary_spine: $rows rows (synthetic seed; existing rows are never replaced)"
fi
# Synthetic citizen registry (seedSyntheticRegistry): silver.citizen,
# identity_xref, enrolment_status and the rest, each created if missing and
# filled only while empty.
if [ "${SEED_SYNTHETIC_REGISTRY:-false}" = true ]; then
  ch --queries-file /setup/synthetic_registry.sql || {
    echo "Seeding the synthetic registry tables in silver failed as $CH_ADMIN_USER. If the error above is" >&2
    echo "ACCESS_DENIED (Code: 497), that user needs CREATE TABLE and INSERT on each of them" >&2
    echo "(backbone-services/clickhouse values, users.sdip_setup.grants)." >&2
    exit 1
  }
  echo "Synthetic registry tables in silver: $(ch --query "SELECT count() FROM system.tables WHERE database = 'silver' AND comment LIKE 'SYNTHETIC%seedSyntheticRegistry%'") present"
fi
