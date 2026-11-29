# Nexa Audit Event Design

Status: proposed Wayfinder resolution asset
Scope: first-version audit taxonomy, event schema, redaction, Workspace scoping, retention, write semantics, and query API

## 1. Goals

Audit Events answer four questions:

1. Who changed a security- or configuration-relevant resource?
2. What changed, without exposing Secret material?
3. Which Workspace and target were affected?
4. When did it happen, and can the event be exported or investigated?

Audit is not a replacement for application logs. High-frequency Worker heartbeats, page views, reads, and routine queue polling are not audit events.

```mermaid
flowchart LR
    Change[Business Change] --> Tx[Same Transaction]
    Tx --> Redact[Redact Secrets]
    Redact --> Store[(audit_events)]
    Store --> Query[Authorized Query]
    Store --> Export[CSV Export]
    Store --> Purge[Retention Cleanup]
```

## 2. Event taxonomy

| Domain | Example events |
| --- | --- |
| Settings | `settings.updated`, `settings.deleted`, `feature_flag.enabled`, `feature_flag.disabled` |
| Credentials | `credential.created`, `credential.validated`, `credential.rotated`, `credential.revoked` |
| GitHub | `github.installation_bound`, `github.repository_connected`, `github.repository_disconnected`, `github.webhook_received` |
| Review configuration | `review_plan.published`, `prompt.published`, `prompt.archived`, `skill.published`, `skill.archived` |
| Workers | `worker.started`, `worker.stopped`, `worker.paused`, `worker.resumed`, `worker.drained`, `worker.failed` |
| Review execution | `review.submitted`, `review.completed`, `review.failed`, `review.retry_requested` |
| Publication | `finding.approved`, `finding.rejected`, `finding.published`, `finding.publish_failed`, `request_changes.submitted` |
| Database | `migration.started`, `migration.completed`, `migration.failed` |

Event names use `<domain>.<entity>.<action>` and are stable identifiers. UI labels are separate presentation metadata.

## 3. Event schema

| Field | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | UUIDv7 |
| `workspace_id` | `uuid` FK | Null for global events |
| `actor_type` | ENUM | `user`, `service`, `system` |
| `actor_user_id` | `uuid` FK | Nullable for system/service events |
| `auth_method` | `text` | For example `session`, `api_key`, `github_app`, `system` |
| `request_id` | `text` | Correlation ID |
| `source_ip` | `text` | Optional, privacy-controlled |
| `user_agent` | `text` | Optional, truncated |
| `action` | `text` | Stable event name |
| `target_type` | `text` | For example `provider_credential` |
| `target_id` | `text` | Stable target identifier |
| `before`, `after` | `jsonb` | Changed fields only |
| `metadata` | `jsonb` | Sanitized context |
| `security_class` | ENUM | `standard`, `security` |
| `created_at` | `timestamptz` | Append-only timestamp |

The table is append-only. Application roles receive `INSERT` and `SELECT` only; updates and deletes are performed by a dedicated retention role.

## 4. Secret redaction

The Audit module accepts structured change data and applies an allowlist-based redaction pass before persistence.

Never stored:

- Provider PAT/API Key plaintext;
- credential ciphertext;
- GitHub Token;
- webhook Secret;
- Authorization headers;
- full environment variable dumps;
- unredacted request bodies containing credentials.

Allowed credential metadata:

- credential ID;
- Provider code;
- status;
- key version;
- masked hint;
- expiration timestamp;
- actor and reason.

Unknown fields are dropped by default, not passed through.

## 5. Workspace scoping

- Global Settings, Provider Catalog, and database migration events may have `workspace_id = null`.
- Workspace Settings, Repository, Review, Prompt, Skill, Worker Profile, and publication events require a Workspace ID.
- Every query applies the caller's Workspace access filter.
- Owner/Admin can query global and Workspace events; Member access is denied in the first version.

## 6. Write semantics

### Transactional events

The following are written in the same PostgreSQL transaction as the business change:

- Setting and Feature Flag updates;
- Credential create/rotate/revoke;
- GitHub installation and repository binding;
- Prompt/Skill publish/archive;
- Finding approval/rejection/publication;
- Request changes submission;
- Migration start/completion/failure.

If the business transaction rolls back, the Audit Event rolls back with it.

### Operational events

Worker start, stop, pause, resume, drain, and failure are recorded as operational events. Heartbeats and routine queue polls are excluded to avoid audit-table growth.

## 7. Retention

| Class | Default retention |
| --- | --- |
| Standard configuration and operational events | 90 days |
| Credential, GitHub, permission, and publication security events | 365 days |

- Global Setting: `platform.audit.retention_days`.
- Security retention may be configured separately.
- Cleanup runs in bounded batches.
- Cleanup writes an Audit Event describing the deleted count and cutoff.
- Active investigations or legal holds can extend retention in a future version.

## 8. Query API

Base path: `/api/platform/v1/audit-events`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/audit-events` | Cursor-paginated event list |
| `GET` | `/audit-events/{id}` | Event detail |
| `POST` | `/audit-events/export` | Asynchronous CSV export request |
| `GET` | `/audit-events/exports/{id}` | Export status/download metadata |

Filters:

- Workspace;
- actor User;
- action;
- target type and ID;
- security class;
- created-at range.

List responses use opaque cursor pagination and stable `created_at, id` ordering.

## 9. Indexes and partitioning

First-version indexes:

- `(workspace_id, created_at desc, id desc)`;
- `(actor_user_id, created_at desc)`;
- `(action, created_at desc)`;
- `(target_type, target_id, created_at desc)`;
- partial index on security events where `security_class = 'security'`.

Monthly partitioning is deferred until event volume justifies it. The interface must not expose physical partition names.

## 10. Deep Audit module interface

| Operation | Responsibility |
| --- | --- |
| `record(event)` | Validate taxonomy, redact, and insert in the current transaction |
| `query(filters, cursor)` | Apply authorization, filters, and cursor pagination |
| `get(event_id)` | Return one authorized event |
| `export(filters)` | Create an authorized export request |
| `purge(cutoff, security_class)` | Delete expired events in bounded batches and audit the cleanup |

Callers provide structured event facts; they do not construct raw SQL, apply redaction, or implement retention.

## 11. Deliberate deferrals

- Monthly partitioning.
- External SIEM streaming.
- Legal hold and investigation workflows.
- Full request/response body capture.
- Real-time alerting and Works Bot notification delivery.
