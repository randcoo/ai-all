---
title: "Choose PostgreSQL roles and migration execution model"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

How should Nexa separate PostgreSQL migration ownership from the runtime application role, grant schema/table privileges, execute Alembic in local and Kubernetes environments, handle transactional DDL and failed imports, and remove `migration_stage` after cutover? Decide the minimum role model and operational safeguards without adding unnecessary database complexity.
