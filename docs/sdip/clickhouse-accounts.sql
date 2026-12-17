-- SDIP accounts on the unified-dev ClickHouse. Run once as an admin:
--   clickhouse client --multiquery --param_rw='<pw>' --param_ro='<pw>' --param_nl='<pw>' < clickhouse-accounts.sql
-- Passwords come from the SOPS secrets; never commit them.
CREATE DATABASE IF NOT EXISTS sdip;
CREATE DATABASE IF NOT EXISTS raw;

CREATE SETTINGS PROFILE IF NOT EXISTS sdip_nl_sql_profile SETTINGS
    readonly = 1, max_execution_time = 10, max_result_rows = 10000,
    max_memory_usage = 2000000000;

-- Loader: read-write on SDIP databases only (dbt, uploads from laptops).
CREATE USER IF NOT EXISTS sdip_rw IDENTIFIED WITH sha256_password BY {rw:String};
GRANT SELECT, INSERT, ALTER, CREATE TABLE, CREATE VIEW, DROP TABLE, DROP VIEW, TRUNCATE, SHOW ON sdip.* TO sdip_rw;
GRANT SELECT, INSERT, ALTER, CREATE TABLE, CREATE VIEW, DROP TABLE, DROP VIEW, TRUNCATE, SHOW ON raw.*  TO sdip_rw;

-- Reader: Trino and Lenspack.
CREATE USER IF NOT EXISTS sdip_read IDENTIFIED WITH sha256_password BY {ro:String};
GRANT SELECT, SHOW ON sdip.* TO sdip_read;

-- AI queries: read-only with limits.
CREATE USER IF NOT EXISTS sdip_nl_sql IDENTIFIED WITH sha256_password BY {nl:String}
    SETTINGS PROFILE 'sdip_nl_sql_profile';
GRANT SELECT, SHOW ON sdip.* TO sdip_nl_sql;
