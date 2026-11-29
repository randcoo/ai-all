# Review Task and Aggregation Data Model

Status: proposed Wayfinder resolution asset
Scope: PostgreSQL-greenfield Review Job, Review Plan/Task, raw and Final Findings, Synthesis, lineage, deduplication, and parent state transitions

## 1. Model overview

```mermaid
erDiagram
    review_plans ||--o{ review_plan_items : contains
    review_jobs ||--o{ review_tasks : snapshots
    review_tasks ||--o{ review_task_attempts : records
    review_tasks ||--o{ review_task_findings : produces
    issue_catalog ||--o{ review_task_findings : classifies
    issue_catalog ||--o{ findings : classifies
    review_jobs ||--o{ review_synthesis_runs : synthesizes
    review_synthesis_runs ||--o{ review_synthesis_decisions : records
    review_synthesis_runs ||--o{ findings : finalizes
    review_task_findings ||--o{ review_synthesis_decisions : decides
    findings ||--o{ review_synthesis_decisions : targets
    findings ||--o{ finding_sources : cites
    review_task_findings ||--o{ finding_sources : sources
```

The model is PostgreSQL-greenfield. No SQLite Job, Finding, polling, or idempotency data is imported. Existing SQLite remains only for Demo/offline development.

## 2. Review Plan

### `agent_runner.review_plans`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `key`, `name`, `description` | `text` | |
| `enabled` | `boolean` | |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

Unique: `(workspace_id, key)` excluding deleted rows.

### `agent_runner.review_plan_items`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `plan_id` | `uuid` FK → `review_plans.id` | `ON DELETE CASCADE` |
| `role` | `text` | For example `security`, `correctness`, `tests` |
| `required` | `boolean` | Default true |
| `order` | `integer` | Positive scheduling order |
| `worker_profile_id` | `uuid` FK → `worker_profiles.id` | |
| `model_profile_id` | `uuid` FK → `model_profiles.id` | |
| `prompt_version_id` | `uuid` FK → `prompt_template_versions.id` | Nullable |
| `skill_version_id` | `uuid` FK → `skill_bundle_versions.id` | Nullable |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `(plan_id, role, model_profile_id)`.

A Review Job snapshots each Plan Item into an immutable Review Task. Later Plan edits do not change existing Jobs.

## 3. Review Job and Task

### `agent_runner.review_jobs`

The Job is the parent request and final human-review unit.

Key fields:

- `id`, `workspace_id`, `repository_id`;
- `pr_number`, `base_branch`, `head_sha`;
- `mode`, `custom_prompt`, `source`;
- `status`: `queued/running/aggregating/completed/failed/partial_failed`;
- `review_status`: human approval aggregate;
- `synthesis_status`: `not_started/running/succeeded/failed/manual`;
- `manual_synthesis`: whether Final Findings are being produced by the human fallback workflow;
- immutable `request_snapshot` and `config_snapshot`;
- final `result`, `raw_output`, `summary`, `error`;
- GitHub Request changes metadata;
- timestamps.

Unique: `(repository_id, pr_number, head_sha)`.

### `agent_runner.review_tasks`

The Task is one specialized execution.

Key fields:

- `id`, `job_id`, `plan_item_id` snapshot reference;
- `role`, `required`, `order`;
- Worker Profile, Model Profile, Provider, Credential owner/reference;
- Prompt/Skill version references, immutable `prompt_snapshot`/`skill_snapshot`, verified checksums, and runtime `config_snapshot`;
- `status`: `queued/running/completed/failed`;
- `attempt_count`, `auto_retry_remaining`, `next_attempt_at`;
- `last_error_class`, `last_error`;
- `worker_id`, `lease_expires_at`;
- Task `result`, `raw_output`, `summary`, `error`;
- queued/started/finished timestamps.

Task configuration is immutable after creation. Human Retry reuses the same snapshot and resets `auto_retry_remaining` to 3.

Prompt and Skill execution snapshots follow the [Manifest contract](prompt-skill-manifest-design.md): published checksums are verified, variables are resolved, and the selected Provider adaptation is copied into the Task before queueing.

### Scheduling

- Required Tasks are eligible before Optional Tasks.
- Within the same required class, order by Plan `order`, then `queued_at`, then `id`.
- Two Reviewer Pods may claim different Tasks concurrently.
- A Task has no dependency on another Task in MVP; all Tasks for a Job can run in parallel when capacity allows.

## 4. Attempts and Leases

`review_task_attempts` records every execution attempt:

- Task ID and attempt number;
- Worker ID and Worker Profile;
- status and error class;
- start/finish timestamps;
- sanitized error.

Claim uses `FOR UPDATE SKIP LOCKED`, sets a 60-second Lease, and starts a 15-second heartbeat. Expired Tasks are recovered by the Reaper according to retry policy.

## 5. Issue taxonomy

### `agent_runner.issue_catalog`

| Column | Type | Notes |
| --- | --- | --- |
| `code` | `text` PK | Stable issue type |
| `display_name` | `text` | |
| `description` | `text` | |
| `default_severity` | `agent_runner.finding_severity` | Optional guidance |
| `enabled` | `boolean` | |
| `created_at`, `updated_at` | `timestamptz` | |

Seed examples: `correctness`, `security`, `tests`, `error_handling`, `performance`, `maintainability`, `documentation`, `other`.

Issue types are reference data, not PostgreSQL ENUMs, so the taxonomy can evolve without schema migration.

## 6. Raw Task Findings

`review_task_findings` stores unmodified model output:

- Task ID;
- severity and issue type;
- title, path, line, side;
- body and suggestion;
- optional translations;
- fingerprint;
- possible-duplicate flag;
- created timestamp.

Raw findings are immutable and never published directly.

## 7. Fingerprints and conflict clustering

The fingerprint groups potentially related opinions without deciding correctness.

Recommended normalized key:

```text
(path, line, side, issue_type)
```

Rules:

- Path is normalized to repository-relative POSIX form.
- Line and side are included because inline location matters.
- Issue type comes from `issue_catalog`.
- Body hash is stored as auxiliary similarity data, not as the primary identity.
- Multiple Task Findings may share a fingerprint.
- Shared fingerprint means “needs comparison”, not “duplicate”.
- Strong-model Synthesis decides accepted, merged, rewritten, rejected, or needs-human-review.

If location is missing or unreliable, the fingerprint falls back to `(path, issue_type, normalized_body_hash)` and `possible_duplicate` is set.

## 8. Synthesis Runs

`review_synthesis_runs` stores each strong-model attempt:

- Job ID and attempt number;
- Provider/Model/Credential/Prompt/contract snapshot;
- status;
- immutable input snapshot and validated output;
- canonical input/output hashes;
- validation result, Provider retry count, repair count, token usage, and duration;
- raw output and sanitized error;
- start/finish timestamps.

A partial unique index allows only one `running` Synthesis per Job. The exact input/output Schema and validation policy are defined in the [Synthesis contract](synthesis-contract-design.md).

## 9. Final Findings and lineage

`findings` contains only human-facing Final Findings:

- Job ID and nullable Synthesis Run ID;
- source type: `task`, `synthesis`, or `manual`;
- confidence, human-review flag, and evidence;
- severity, issue type, fingerprint;
- title, path, line, side;
- body, suggestion, translations;
- review/publication status and GitHub metadata;
- timestamps.

`review_synthesis_decisions` records exactly one decision per Task Finding per Synthesis Run, including rejected sources and their optional target Final Finding.

`finding_sources` links each Final Finding to its non-rejected Task Finding sources:

- `finding_id`;
- `task_finding_id`;
- `decision`: `accepted/merged/rewritten/needs_human_review`;
- sanitized metadata.

A Final Finding newly introduced by Synthesis has no Task Finding source, uses `source_type=synthesis`, and must include source evidence plus `needs_human_review=true`. A Manual Synthesis Final Finding has no Synthesis Run, uses `source_type=manual`, and may retain explicit Task Finding source links.

## 10. Parent state transitions

```mermaid
stateDiagram-v2
    [*] --> queued: job + tasks created
    queued --> running: first Task claimed
    running --> aggregating: all Required Tasks terminal
    running --> partial_failed: Required Task permanently failed
    aggregating --> completed: synthesis succeeds
    aggregating --> partial_failed: synthesis fails
    partial_failed --> aggregating: human fixes/retries Required Task
    partial_failed --> aggregating: human retries synthesis
    partial_failed --> aggregating: human enables manual synthesis
    aggregating --> completed: manual findings are ready
```

Rules:

- Optional Task failure does not block aggregation but is recorded as incomplete coverage.
- Required Task failure moves the Job to `partial_failed`; no Final Findings are auto-published.
- Synthesis failure moves the Job to `partial_failed`; a human may retry or enable Manual Synthesis.
- Manual Synthesis sets `manual_synthesis=true` and `synthesis_status=manual`; its Final Findings still require human approval.
- Parent status is persisted for query performance and updated by Task/Coordinator transactions.
- Humans cannot edit parent status directly.

## 11. Deep module interface

| Operation | Responsibility |
| --- | --- |
| `create_job_from_plan(job_input, plan)` | Snapshot Plan Items into Tasks |
| `claim_next_task(worker)` | Atomic FIFO/required-first Claim + Lease + Attempt |
| `complete_task(task_id, result)` | Persist raw findings and update parent state |
| `fail_task(task_id, error_class, error)` | Apply retry or terminal failure |
| `retry_task(task_id)` | Reset retry budget to 3 and requeue |
| `synthesize(job_id, model_profile)` | Invoke the deep Synthesis module, including Provider snapshot, validation, one repair, and atomic persistence |
| `enable_manual_fallback(job_id, actor)` | Switch a failed Job to human-authored Final Findings |
| `get_job_detail(job_id)` | Return parent, Tasks, raw findings, synthesis, final findings |

Callers do not implement fingerprinting, source lineage, parent-state derivation, or duplicate handling.

## 12. API representation

- Job detail includes Final Findings for human review.
- Task endpoints expose raw Task Findings and status for audit/comparison.
- Synthesis endpoint exposes input/output metadata and lineage, not Secret values.
- Publication API accepts only Final Finding IDs with `status=approved`.

## 13. Greenfield decision

- No SQLite Job/Finding/polling/idempotency import is designed.
- No `migration_stage` schema or legacy Task is created.
- Existing test PRs may be re-reviewed from scratch against PostgreSQL.
- SQLite remains a Demo/offline adapter only.

## 14. Deliberate deferrals

- Exact UI comparison of raw and Final Findings.
- Future Plan versioning beyond immutable Job snapshots.
- Future cross-Job deduplication or historical similarity search.
