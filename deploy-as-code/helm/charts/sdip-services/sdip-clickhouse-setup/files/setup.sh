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
# Databases SDIP no longer uses (RETIRED_DATABASES, e.g. "raw silver" after the move to ubi): drop the
# synthetic tables SDIP's seed made there (their comment starts with SYNTHETIC), then each database if
# nothing else is left in it. Tables anyone else made are never touched.
# Each query's result is assigned first, so a failed query stops the Job (set -e) rather than reading as "none".
for db in ${RETIRED_DATABASES:-}; do
  exists=$(ch --query "SELECT count() FROM system.databases WHERE name = '$(lit "$db")'") || hint
  [ "$exists" = 1 ] || continue
  synthetic=$(ch --query "SELECT name FROM system.tables WHERE database = '$(lit "$db")' AND comment LIKE 'SYNTHETIC%'") || hint
  for t in $synthetic; do
    ch --query "DROP TABLE IF EXISTS \`$db\`.\`$t\`" || hint
    echo "Dropped the retired synthetic table $db.$t"
  done
  left=$(ch --query "SELECT count() FROM system.tables WHERE database = '$(lit "$db")'") || hint
  if [ "$left" = 0 ]; then
    ch --query "DROP DATABASE IF EXISTS \`$db\`" || hint
    echo "Dropped the empty retired database $db"
  else
    echo "Kept the retired database $db: it still holds tables SDIP's seed did not make"
  fi
done
# Synthetic unified beneficiary registry (seedSyntheticRegistry): ubi.citizen and ubi.link, written by
# ubi_seed.py (the init container) into /work. A table is recreated only when its comment does not carry
# this generator's version and the table holds the rows= count the comment names (the comment is set when the
# table is created, before it is filled, so a failed run's part-filled table is refilled).
if [ "${SEED_SYNTHETIC_REGISTRY:-false}" = true ]; then
  version=$(cat /work/clickhouse.version)
  have=$(ch --query "SELECT count() FROM system.tables WHERE database = 'ubi' AND name IN ('citizen', 'link') AND position(comment, '$(lit "$version") rows=') > 0 AND total_rows = toUInt64OrNull(extract(comment, ' rows=([0-9]+):'))")
  if [ "$have" = 2 ]; then
    echo "ubi.citizen and ubi.link already hold seed $version"
  else
    ch --queries-file /work/clickhouse.sql || {
      echo "Seeding ubi.citizen and ubi.link failed as $CH_ADMIN_USER. If the error above is ACCESS_DENIED (Code: 497)," >&2
      echo "that user needs CREATE TABLE, DROP TABLE and INSERT on ubi.citizen and ubi.link" >&2
      echo "(backbone-services/clickhouse values, users.sdip_setup.grants)." >&2
      exit 1
    }
    echo "Seeded $version"
  fi
  echo "ubi.citizen: $(ch --query "SELECT count() FROM ubi.citizen") rows; ubi.link: $(ch --query "SELECT count() FROM ubi.link") rows (synthetic)"
fi
