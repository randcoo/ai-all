-- Run as a PostgreSQL administrator before Alembic.
-- Passwords are supplied by environment variables, never hard-coded here.

\getenv migrator_password NEXA_MIGRATOR_PASSWORD
\getenv runtime_password NEXA_RUNTIME_PASSWORD
\getenv retention_password NEXA_AUDIT_RETENTION_PASSWORD

SELECT format('CREATE ROLE nexa_migrator LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'migrator_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexa_migrator')
\gexec

SELECT format('CREATE ROLE nexa_runtime LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'runtime_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexa_runtime')
\gexec

SELECT format('CREATE ROLE nexa_audit_retention LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'retention_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexa_audit_retention')
\gexec

GRANT CONNECT ON DATABASE ai_factory TO nexa_migrator, nexa_runtime, nexa_audit_retention;
GRANT CREATE ON DATABASE ai_factory TO nexa_migrator;
GRANT CREATE ON SCHEMA public TO nexa_migrator;
