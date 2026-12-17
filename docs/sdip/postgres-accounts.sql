-- SDIP analytics database on PostgreSQL. Run once as an admin with psql:
--   psql -v rw_pw='<pw>' -v ro_pw='<pw>' -f postgres-accounts.sql
-- Passwords come from the SOPS secrets; never commit them.
SELECT 'CREATE ROLE sdip_analytics_rw LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'sdip_analytics_rw') \gexec
SELECT 'CREATE ROLE sdip_analytics_ro LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'sdip_analytics_ro') \gexec
ALTER ROLE sdip_analytics_rw PASSWORD :'rw_pw';
ALTER ROLE sdip_analytics_ro PASSWORD :'ro_pw';
SELECT 'CREATE DATABASE sdip_analytics OWNER sdip_analytics_rw' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'sdip_analytics') \gexec

\connect sdip_analytics
-- Loader owns the data; reader sees everything the loader creates.
GRANT CONNECT ON DATABASE sdip_analytics TO sdip_analytics_ro;
GRANT USAGE ON SCHEMA public TO sdip_analytics_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO sdip_analytics_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE sdip_analytics_rw IN SCHEMA public GRANT SELECT ON TABLES TO sdip_analytics_ro;
