# Execution log — PostgreSQL Final Finding Console

## 2026-12-01 — Implementation and verification

### Contract and client

- Added canonical PostgreSQL Job listing (`GET /api/agent-runner/v1/workspaces/{workspace_id}/review-jobs`), metadata-only Job detail (`GET /api/agent-runner/v1/review-jobs/{job_id}`), and Worker status (`GET /api/agent-runner/v1/admin/workers`). Both Job projections include repository identity and finding counts while excluding request/configuration snapshots and raw output. Internal queue callers retain the full snapshot-bearing `get_job` operation.
- Fixed canonical Review Queue router precedence so the PostgreSQL Worker route is not shadowed by the legacy SQLite router.
- Replaced Live SQLite review/finding calls with canonical Job and Final Finding routes. Workspace context is mandatory. Severity/side adaptation and structured RFC 9457 errors live at the client seam.
- PATCH and decision requests require the last displayed strong ETag in `If-Match`; the client fails closed with 428 when it is unavailable. Existing human-triggered publication routes remain separate.

### Console integration

- Added truthful loading, empty, outage/retry, disabled-module, conflict, publishing, and published states. Live failures never substitute Demo or SQLite data.
- Existing Jobs and Findings remain visible when module master or Review execution is disabled; new execution controls remain disabled.
- Added complete zh/ko translation editing, canonical evidence display, and source lineage. Incomplete translations are omitted from PATCH; approval validation remains authoritative in PostgreSQL.
- On 409/428 during editing, the draft remains open with its original ETag. The Console fetches and displays the latest saved version; the user explicitly keeps their draft or loads the latest version before saving again. Background refreshes never replace the ETag pinned when editing opened.
- Detail-load failures clear stale Findings and close editing. Decision conflicts remain visible after refresh so the human can review the latest ETag before retrying.
- Demo creation remains available only in the Demo adapter.

### Verification evidence

- Backend unit regression: `python -m pytest tests -q --ignore=tests/postgresql` — 271 passed.
- PostgreSQL regression against isolated PostgreSQL 16 `nexa-postgres-baseline`: `python -m pytest tests/postgresql -q` — 117 passed.
- Frontend: `npm test -- --run` — 48 passed.
- Production bundle: `npm run build` — TypeScript and Vite passed.
- Playwright Demo/Settings/live PostgreSQL acceptance: `npm run test:e2e -- postgresql-final-finding-console.spec.ts nexa.spec.ts settings-console.spec.ts` with `NEXA_E2E_POSTGRES_URL`, `NEXA_E2E_PYTHON`, `NEXA_E2E_API_URL`, `VITE_API_BASE_URL`, and `CHROMIUM_PATH` — 3 passed. The live test seeded a real PostgreSQL Job/Final Finding, verified detail repository identity and counts, approved it through the canonical API, sent a real PATCH with `If-Match`, reread the persisted record, then induced a real concurrent PATCH and verified the Console preserved the conflicting draft without overwriting newer server state.
- OpenSpec: `openspec validate postgresql-final-finding-console --strict` — valid.
- `git diff --check` — passed.

### Acceptance scope and limitations

- The live browser test exercises PostgreSQL and the production Console, not Provider execution or GitHub publication. It does not claim real Qoder/Codex/GHES acceptance.
- The acceptance database was the isolated local `ai_factory`, migrated to Alembic head `0007_runtime_migration_guard`; fixture data is explicitly named `console-acceptance`.
- PostgreSQL Worker status reports registered Pod lifecycle and queue counts. It does not invent a desired replica count from Worker Profiles; only Demo supplies `configured` capacity. A deployment replica-count source remains a follow-up.
- Live severity summary badges are not inferred from incomplete list metadata; individual Final Findings display canonical severity. Adding per-severity counts to the metadata contract is a follow-up.
- Multi-user authorization and Workspace selection remain outside this change; API-key authentication and the configured single Workspace are used.
