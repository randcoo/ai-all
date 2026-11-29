# GitHub App Routing and CLI Fallback Design

Status: proposed Wayfinder resolution asset
Scope: GHES Installation lifecycle, Workspace binding, repository selection, webhook routing, idempotency, fork handling, CLI supplemental sync, PAT fallback, failure visibility, and secret boundaries

## 1. Fixed architecture

- One configured GitHub Enterprise Server instance; no public `github.com` dependency.
- One global GitHub App webhook endpoint for that enterprise instance.
- One GitHub App registration with global permissions, events, private key, and webhook secret.
- Installations map to Workspaces through an explicit many-to-many binding.
- Repositories are explicitly selected per Workspace and reference their source Installation or Service Account Connection.
- Webhooks are primary in App mode; CLI synchronization is supplemental and disabled by default.
- A Workspace-level Service Account PAT mode is available when App installation is not permitted.
- Human approval remains mandatory before publication.

```mermaid
flowchart LR
    GH[GitHub App] -->|signed webhook| WH[Global Webhook Endpoint]
    WH --> Verify[HMAC + Delivery dedupe]
    Verify --> Route[Installation / Repository mapping]
    Route --> Head[Fetch current PR Head]
    Head --> Queue[Review Job]
    Admin[Settings Admin] --> Bind[Workspace Binding]
    Admin --> Sync[Manual / optional CLI Sync]
    Sync --> Route
```

## 2. Enterprise and access modes

### GitHub Enterprise Server

- `github_enterprise_instances` stores the GHES host and enabled state.
- REST, GraphQL, Git, App installation callback, and CLI host configuration derive from that instance.
- The first version supports one enterprise instance; the schema does not hard-code the host.
- Internal/Private GitHub App only; enterprise administrators install it.

### Access mode

| Mode | Identity | Webhook | CLI sync | Publication |
| --- | --- | --- | --- | --- |
| `github_app` | Installation access token | Yes | Optional | Yes, after approval |
| `service_account_pat` | Workspace service account PAT | No | Primary | Yes, after approval |
| `read_only` | Read-only token or anonymous public access | No | Manual | No |

- Service Account PAT mode is default-off and explicitly enabled per Workspace.
- Settings always displays the current access mode.
- When App mode becomes active, PAT polling stops automatically.
- Mode changes emit Audit Events.

## 3. Installation lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: install callback
    pending --> active: permissions and repositories verified
    pending --> error: validation or API failure
    active --> suspended: GitHub suspension
    suspended --> active: unsuspend and reconcile
    active --> deleted: uninstall
    suspended --> deleted: uninstall
    error --> pending: retry
    deleted --> pending: reinstall
```

Rules:

- `pending`: Installation discovered but not yet verified or bound.
- `active`: token issuance, permissions, and repository enumeration succeeded.
- `suspended`: GitHub blocked the installation; no new jobs or sync.
- `deleted`: access revoked; history remains read-only.
- `error`: last synchronization/token operation failed; Retry is available.

Every transition writes an Audit Event.

## 4. Workspace binding and repository selection

### Binding

`workspace_github_installations` is many-to-many:

- One Installation may serve multiple Workspaces.
- One Workspace may bind multiple Installations.
- Each binding records `is_primary`, status, and synchronization timestamps.
- Binding requires Owner/Admin authorization.
- A valid GitHub signature proves origin, not Workspace tenancy; unmapped or ambiguous events are rejected.

### Repositories

- Default is explicit selection, not “all repositories”.
- Settings shows organizations, then repositories under each organization.
- `repositories.installation_id` or `service_account_connection_id` identifies the access source used for that repository.
- Exactly one access source is active for a Repository at a time.
- Store immutable GitHub repository ID plus mutable owner/name/full_name.
- Connect/Disconnect updates `enabled`; Remove deletes the registration but preserves historical Jobs.
- Renames and transfers are reconciled by GitHub ID, not by slug alone.

## 5. Fork pull requests

- Route and authorize against the base repository and Installation.
- Fetch `refs/pull/<n>/head` from the base repository.
- Verify the fetched commit matches the event/current Head SHA.
- Never clone an arbitrary URL supplied by the head repository payload.
- If base Installation credentials cannot access the PR ref, mark the Job failed with a typed permission error.

## 6. Webhook event policy

| Event/action | Behavior |
| --- | --- |
| `pull_request.opened` | Create Review Job |
| `pull_request.reopened` | Create Review Job if Head SHA is new |
| `pull_request.synchronize` | Create Review Job if Head SHA is new |
| `pull_request.ready_for_review` | Create Review Job if draft policy allows |
| `pull_request.edited` | Ignore by default; optional Workspace Setting |
| `pull_request.closed` | No new Job; optionally mark stale work |
| `pull_request.converted_to_draft` | Ignore by default |
| `installation.*` | Update lifecycle and permissions |
| `installation_repositories.*` | Apply repository deltas and schedule reconciliation |
| `ping` | Return success after signature verification |

## 7. Webhook processing

1. Read raw body and verify `X-Hub-Signature-256` before parsing.
2. Persist `X-GitHub-Delivery` as a unique idempotency key.
3. Acknowledge with 2xx within 10 seconds.
4. Resolve Installation by verified payload `installation.id`.
5. Resolve Repository by immutable GitHub repository ID.
6. Resolve Workspace binding and verify repository access.
7. Fetch current PR state and Head SHA.
8. Ignore stale/out-of-order SHA events.
9. Create a Review Job using Head SHA idempotency.
10. Publish an Audit Event for accepted, ignored, stale, or failed delivery.

Duplicates and out-of-order delivery are expected. Redelivery reuses the Delivery ID.

## 8. CLI supplemental synchronization

### Default behavior

- Automatic CLI polling is off by default.
- Settings provides manual Refresh.
- A Workspace Setting may enable low-frequency reconciliation.

### Identity

- App mode uses the Installation access token for service synchronization.
- PAT fallback mode uses the Workspace Service Account Connection and the configured GHES host.
- User `gh auth login` credentials are for local troubleshooting only.
- `GH_TOKEN` takes precedence over `GITHUB_TOKEN`; the sync adapter must set the intended identity and host explicitly.

### Sync run

Each sync records:

- trigger: manual, scheduled, or recovery;
- Installation and Workspace;
- start/finish time;
- repositories scanned;
- PRs discovered;
- jobs created;
- stale/ignored events;
- error code and sanitized message.

CLI sync does not replace webhook signature verification, lifecycle callbacks, Workspace authorization, or human approval.

## 9. Token and secret boundaries

- GHES host and enterprise instance configuration are stored explicitly.
- App private key and webhook secret are supplied by the enterprise administrator through deployment Secrets.
- Service Account PAT is stored encrypted or as a Secret reference on the Workspace connection; it is never returned by the API.
- Database stores secret references, never private key, webhook secret, or PAT plaintext.
- Installation access tokens expire after one hour and may be cached encrypted with key version and expiry.
- Exact token ciphertext format follows the Provider credential encryption decision.
- App-level secrets have global blast radius and are never included in Audit payloads.

## 10. Failure visibility in Settings

Each Installation shows:

- lifecycle status;
- last successful sync;
- last error code and sanitized message;
- consecutive failure count;
- Retry action;
- bound Workspaces and repository count.

Each Repository shows:

- enabled state;
- last sync;
- last error;
- Retry action.

Global webhook health shows:

- last successful Delivery;
- recent failed Deliveries;
- signature failures;
- unmapped Installation/Repository counts.

Failures emit Audit Events and never silently switch to another identity or Workspace.

## 11. API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/webhooks/github/app` | Global signed App webhook |
| `GET` | `/api/integrations/v1/github/installations` | List discovered Installations |
| `POST` | `/api/integrations/v1/github/installations/{id}/bind` | Bind to Workspace |
| `DELETE` | `/api/integrations/v1/github/installations/{id}/bind` | Unbind Workspace |
| `GET` | `/api/integrations/v1/github/repositories` | Organization/repository tree |
| `POST` | `/api/integrations/v1/github/service-account` | Create or rotate Workspace PAT connection |
| `DELETE` | `/api/integrations/v1/github/service-account` | Revoke Workspace PAT connection |
| `PATCH` | `/api/integrations/v1/github/repositories/{id}` | Connect/disable/update registration |
| `POST` | `/api/integrations/v1/github/sync` | Manual supplemental sync |
| `POST` | `/api/integrations/v1/github/installations/{id}/retry` | Retry failed lifecycle/sync |
| `GET` | `/api/integrations/v1/github/webhook-events` | Recent Delivery status |

All management APIs require platform/Workspace authorization. The webhook uses HMAC instead of API Key.

## 12. Deep GitHub Integration interface

| Operation | Responsibility |
| --- | --- |
| `verify_webhook(raw_body, headers)` | Signature and Delivery validation |
| `route_webhook(event)` | Installation/repository/Workspace resolution |
| `bind_installation(installation_id, workspace_id)` | Authorized many-to-many binding |
| `sync(trigger, scope)` | Installation-token reconciliation |
| `list_repository_tree(workspace_id)` | Organization → repository view |
| `retry(installation_id)` | Retry lifecycle/token/sync failure |
| `issue_token(installation_id)` | Encrypted short-lived token cache |

Callers do not implement JWT, token renewal, webhook routing, deduplication, or Workspace authorization.

## 13. Deliberate deferrals

- Public `github.com` App registration and multi-enterprise routing.
- Automatic CLI polling schedules beyond a simple Workspace interval.
- GitHub organization administration beyond repository Contents and Pull Requests.
- Full user authentication and Membership UI.
- Exact encrypted Installation-token envelope.
- Multi-region webhook ingress and delivery replay automation.
