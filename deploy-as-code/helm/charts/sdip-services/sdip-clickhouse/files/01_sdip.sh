#!/bin/bash
# Runs once, on an empty data volume. Recreates SDIP's SQL-defined objects.
set -euo pipefail
ch() { clickhouse client --user default --password "$CLICKHOUSE_PASSWORD" --multiquery "$@"; }

ch --query "
CREATE DATABASE IF NOT EXISTS raw;

CREATE USER IF NOT EXISTS read_user IDENTIFIED WITH sha256_password BY '${CLICKHOUSE_READ_USER_PASSWORD}';
GRANT SHOW, SELECT ON *.* TO read_user;

CREATE USER IF NOT EXISTS nl_sql_user IDENTIFIED WITH sha256_password BY '${CLICKHOUSE_NL_SQL_USER_PASSWORD}'
    DEFAULT DATABASE default SETTINGS PROFILE 'nl_sql_profile';
GRANT SHOW, SELECT ON *.* TO nl_sql_user;

CREATE FUNCTION IF NOT EXISTS random AS () -> rand();
"
ch --queries-file /docker-entrypoint-initdb.d/02_udfs.sql.inc
