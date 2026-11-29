# Execution Log

## 2026-11-29 — Environment verification

- Confirmed the OpenSpec change has complete proposal, specs, design, and tasks.
- Confirmed `openspec validate postgresql-schema-baseline --strict` passes.
- Confirmed the host has no running PostgreSQL instance and no global OpenSpec CLI.
- Started temporary PostgreSQL 16 container `nexa-postgres-baseline` on local port `55432` with database `ai_factory`.
- Verified readiness with `docker exec nexa-postgres-baseline pg_isready -U postgres -d ai_factory`; result: accepting connections.
- Confirmed PostgreSQL server version `16.16`.
- Created temporary `nexa_migrator`, `nexa_runtime`, and `nexa_audit_retention` login roles with no superuser, CREATEDB, or CREATEROLE attributes for local privilege tests.
- No credential values are recorded in this log.

## 2026-11-29 — First TDD slice

- Added `backend/tests/postgresql/test_baseline.py`.
- Red: test collection failed with `ModuleNotFoundError: alembic`.
- Added SQLAlchemy, Alembic, and psycopg dependencies; installed them in the existing project virtualenv.
- Added canonical SQLAlchemy metadata for 45 tables across `platform`, `integrations`, and `agent_runner`.
- Added Alembic environment, advisory lock, baseline revision, triggers, grants, and reference seeds.
- Fixed test database role/schema bootstrap and reserved-word quoting found during red/green cycles.
- Green: `NEXA_TEST_POSTGRES_ADMIN_URL=... NEXA_TEST_POSTGRES_MIGRATOR_URL=... .venv/bin/python -m pytest tests/postgresql/test_baseline.py -q` → `1 passed`.

## 2026-11-29 — Baseline verification

- Added foreign-key, published-version immutability, Review Job/Task snapshot immutability, single-running Synthesis, role privilege, Audit retention, advisory lock, drift detection, and non-destructive downgrade tests.
- Added `app.db.verify` CLI for schemas, tables, ENUMs, indexes, seeds, revision, and role privileges.
- Verified role bootstrap SQL is idempotent.
- Full backend regression with PostgreSQL URLs: `114 passed, 1 warning`.
- Applied `alembic upgrade head` to local `ai_factory` using `MIGRATOR_DATABASE_URL`.
- `python -m app.db.verify --json` reported valid: 45 tables, 23 ENUMs, 109 indexes, 8 Issue seeds, Provider seeds `qoder`/`codex`, and expected Runtime/Retention privileges.
- Added automatic indexes for every foreign key not covered by a primary/unique index; all index names are unique and at most 63 characters.
- Fixed Alembic to honor `MIGRATOR_DATABASE_URL`/`DATABASE_URL`; verified the CLI path against local `ai_factory`.
- Compared all 45 documented tables and every column against SQLAlchemy metadata: exact match.
- Added `.github/workflows/backend.yml` with PostgreSQL 16, role bootstrap, and the full backend/PostgreSQL test command.
- Updated backend README, AGENTS.md, configuration, data-model, security, and testing documentation.
