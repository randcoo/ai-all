# GitHub App installation and webhook findings

Checked **2026-11-28** against current GitHub developer documentation (REST examples use `X-GitHub-Api-Version: 2026-03-10`). This is fact-finding, not a product decision. Nexa's fixed inputs are GitHub App installation as the primary integration, webhooks primary with CLI supplemental, repository **Contents: read** and **Pull requests: read/write**, two Worker threads, and human-approved publication ([confirmed direction](../tickets/confirm-postgresql-settings-and-worker-direction.md), [repository constraints](../../../AGENTS.md)).

## Required permission and event surface

| Permission | Why it is required | Source |
| --- | --- | --- |
| **Contents: read** | Read repository content, blobs, trees and commits; authenticate HTTP Git clone/fetch. `Workflows` is additionally needed only to edit `.github/workflows` files. | [Permission selection][permissions], [endpoint/permission map][permission-map], [installation authentication][auth] |
| **Pull requests: read/write** | Read/list PRs and files; create inline review comments and PR reviews. These `/pulls/.../comments` and `/pulls/.../reviews` endpoints require Pull requests write, not Issues write. | [endpoint/permission map][permission-map] |
| **Metadata: read** | Read repository metadata; also the minimum permission for the optional `repository` event. | [endpoint/permission map][permission-map], [event reference][events] |

No Administration, Checks, Statuses, Issues, or organization permission is inherently required by the confirmed read/review/publish scope. GitHub advises requesting the minimum permissions; insufficient REST permission returns `403` ([permission selection][permissions]).

- Manually subscribe to **`pull_request`**; it requires Pull requests read. GitHub subscribes at event level, so Nexa must filter actions. `opened`, `reopened`, and `synchronize` cover the basic review queue. `ready_for_review`, `closed`, `converted_to_draft`, and `edited` matter only if Nexa's policy handles drafts, stale jobs, or changed PR inputs such as the base branch ([event reference][events], [webhook practices][practices]).
- **`installation`** and **`installation_repositories`** are delivered to every GitHub App by default and cannot be manually subscribed. Handle `created`, `deleted`, `new_permissions_accepted`, `suspend`, `unsuspend`, plus repository-access `added`/`removed` ([event reference][events]).
- Optional robustness events: **`installation_target`** for installed-account rename and **`repository`** for rename/transfer/archive changes. GitHub Apps do **not** receive `repository.deleted`, so disappearance requires reconciliation ([event reference][events]).
- Handle **`ping`** as webhook configuration verification. `pull_request_review`, `pull_request_review_comment`, and `issue_comment` are not required merely to publish a review; subscribe only if Nexa consumes those activities ([event reference][events]).

## Authentication and reconciliation APIs

- App-level calls use an RS256 JWT with `iss` = client ID or app ID (client ID recommended), `iat` preferably 60 seconds in the past, and `exp` no more than 10 minutes ahead; send `Authorization: Bearer <JWT>`. Use it for `GET /app/installations`, `GET /app/installations/{installation_id}`, and token creation ([JWT guide][jwt], [Apps REST][apps-rest]).
- Exchange the JWT at `POST /app/installations/{installation_id}/access_tokens` for an installation access token. It expires after **one hour**. Optional `repositories`/`repository_ids` (up to 500) and `permissions` narrow the token, but cannot exceed the installation's grants. Use `Authorization: Bearer <installation-token>` for REST/GraphQL and as the HTTP Git password with Contents permission ([installation authentication][auth], [Apps REST][apps-rest]).
- Current tokens are opaque `ghs_APPID_JWT` strings of about **520 characters**, not the legacy 40-character format; permissions, repository scoping, endpoint, and one-hour expiry are unchanged ([GitHub changelog][token-format]).
- Reconcile with JWT-authenticated, paginated `GET /app/installations` and installation lookup, then IAT-authenticated, paginated `GET /installation/repositories` (100 per page maximum). `GET /repos/{owner}/{repo}/installation` can also discover an installation ID ([Apps REST][apps-rest], [Installations REST][installations-rest], [installation authentication][auth]).

## Installation lifecycle facts

- An installation belongs to a **user or organization account**, not a Nexa Workspace, and may cover many repositories. The same App can be installed on multiple accounts. Installers choose all repositories or selected repositories; an IAT cannot exceed that choice ([third-party installation][install], [installation authentication][auth]).
- A public App can be installed by any account; a private App only on its owner's account. Organization owners can install; repository admins can install without organization permissions only for repositories they administer, subject to organization policy ([visibility][visibility], [third-party installation][install]).
- The optional **Setup URL** is a post-install/update browser redirect, distinct from webhooks and the user-authorization callback URL. Its `installation_id` can be spoofed. JWT lookup can confirm an installation exists, but binding it to a Nexa user/Workspace still requires Nexa authorization; GitHub's documented user check uses a user access token ([Setup URL][setup], [registration][registration]).
- On `installation.created`, verify the installation and enumerate accessible repositories. On `installation_repositories`, apply deltas but also reconcile the full list: `repositories_removed` is empty when selection changes from all to selected ([event reference][events]).
- On `new_permissions_accepted`, refresh effective permissions; unapproved changes leave the installation on its old permissions. On `suspend`, account API and webhook access is blocked; unsuspend must be performed by the same category of actor that suspended it. On `deleted`, that account's access is lost ([permission selection][permissions], [suspension][suspension], [installed-App management][installed-apps]).
- For one App registration, webhook URL, secret, requested permissions, and event subscriptions are global; installations do not have independent webhook URLs or secrets. Effective installation grants can differ, and IATs can only narrow them ([App webhooks][app-webhooks], [registration][registration], [installation authentication][auth]).

## Webhook routing and verification

1. **Verify before parsing or routing.** Configure a high-entropy secret and HTTPS. Compute HMAC-SHA256 over the exact raw request bytes, require `X-Hub-Signature-256: sha256=<hex>`, and compare in constant time; reject missing/mismatched signatures. `X-Hub-Signature` is SHA-1 legacy only. Proxies must not alter body or headers; payloads are capped at 25 MB ([validation][validation], [event reference][events], [practices][practices]).
2. **Use the right identifiers.** `X-GitHub-Event` selects the handler and `X-GitHub-Delivery` is the delivery GUID. `X-GitHub-Hook-ID` identifies the webhook. `X-GitHub-Hook-Installation-Target-ID` identifies the resource where the webhook was created; it is **not** the App installation ID. Route repository events using verified payload `installation.id`, `repository.id`, PR `number`, and `pull_request.head.sha`; installation events use `installation.id`/account ([event reference][events], [PR REST][pulls-rest]).
3. **Workspace authorization remains Nexa's responsibility.** Payloads contain no `workspace_id`; a valid GitHub signature proves origin/integrity, not Nexa tenancy. An authenticated installation-to-Workspace/repository mapping is therefore required, and unmapped or ambiguous events cannot safely select an arbitrary Workspace ([event reference][events], [repository constraints](../../../AGENTS.md)).
4. **Assume at-least-once, unordered delivery.** Delivery is best effort; duplicates, stale payloads, and out-of-order arrivals are possible. Redelivery reuses `X-GitHub-Delivery`, so persist it as an idempotency key and fetch current PR state/head SHA before queueing or publishing ([delivery semantics][delivery-semantics], [practices][practices]).
5. **Acknowledge quickly.** Durably record/enqueue the event, then return 2XX within **10 seconds**; perform API calls and reviews asynchronously. GitHub does not automatically redeliver failures. Manual App-webhook redelivery is limited to the past **three days** and is available to the App owner/managers or through JWT-authenticated delivery APIs ([practices][practices], [redelivery][redelivery], [App webhook REST][webhook-rest]).
6. Treat payload text, repository content, PR head/base metadata, and sender as untrusted. Do not derive API hosts from payload URLs or log tokens/secrets; publication still requires Nexa's human approval gate ([repository constraints](../../../AGENTS.md)).

## Repository access and multi-Workspace constraints

- Key routing and audit records by GitHub **IDs**, not only mutable `login`/`full_name`; account and repository rename events exist, while repository deletion is not delivered to Apps ([event reference][events]).
- PRs have distinct base and head repositories, especially for forks. Route/authorize against the event's base `repository.id` and installation; do not infer access to an arbitrary `head.repo`. Validate the fetched head SHA, and test the existing `refs/pull/<n>/head` fetch strategy with base-installation credentials on fork PRs ([PR REST][pulls-rest], [repository constraints](../../../AGENTS.md)).
- Installation rate limits are shared across repositories in one installation: normally 5,000 requests/hour, scaling to 12,500; GitHub Enterprise Cloud organization installations get 15,000. Secondary limits include 100 concurrent REST/GraphQL requests and content-creation limits. Honor `x-ratelimit-*`, `retry-after`, and backoff; multiple Workspaces sharing an installation share this budget ([rate limits][rates]).
- The App private key and webhook secret have App-wide blast radius, unlike per-user Provider credentials. Token length/redaction, secret storage, and rotation must accommodate the current token format and the existing no-plaintext-in-logs/API/tickets rule ([token-format][token-format], [repository constraints](../../../AGENTS.md)).

## GitHub CLI as supplemental synchronization

`gh api` is an authenticated HTTP client, and `GH_TOKEN` takes precedence over `GITHUB_TOKEN` and stored credentials. `gh auth login` is user PAT/OAuth authentication, not GitHub App installation lifecycle management. CLI/API reconciliation can recover current PR/installation state, but it does not replace signature verification, lifecycle callbacks, Workspace authorization, deduplication, or human approval. Using an IAT keeps supplemental calls under the same installation scope, identity, and rate budget ([CLI environment][gh-env], [CLI API][gh-api], [CLI login][gh-login], [rate limits][rates]).

## Sources

- [Authentication as an installation][auth] and [JWT generation][jwt]
- [Apps REST][apps-rest], [Installations REST][installations-rest], [App webhook REST][webhook-rest]
- [Permission selection][permissions] and [endpoint/permission map][permission-map]
- [Webhook events and payloads][events], [App webhook configuration][app-webhooks]
- [Signature validation][validation], [webhook practices][practices], [delivery semantics][delivery-semantics], [redelivery][redelivery]
- [Setup URL][setup], [registration][registration], [installation][install], [visibility][visibility], [suspension][suspension], [installed-App management][installed-apps]
- [PR REST][pulls-rest], [rate limits][rates], [current token format][token-format]
- [GitHub CLI environment][gh-env], [API][gh-api], [login][gh-login]

[auth]: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation
[jwt]: https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-json-web-token-jwt-for-a-github-app
[apps-rest]: https://docs.github.com/en/rest/apps/apps?apiVersion=2026-03-10
[installations-rest]: https://docs.github.com/en/rest/apps/installations?apiVersion=2026-03-10
[webhook-rest]: https://docs.github.com/en/rest/apps/webhooks?apiVersion=2026-03-10
[permissions]: https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app
[permission-map]: https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps?apiVersion=2026-03-10
[events]: https://docs.github.com/en/webhooks/event-payloads
[app-webhooks]: https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/using-webhooks-with-github-apps
[validation]: https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries
[practices]: https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks
[delivery-semantics]: https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/issue-status-webhooks-and-workflows#delivery
[redelivery]: https://docs.github.com/en/webhooks/testing-and-troubleshooting-webhooks/redelivering-webhooks
[setup]: https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/about-the-setup-url
[registration]: https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app
[install]: https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party
[visibility]: https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/making-a-github-app-public-or-private
[suspension]: https://docs.github.com/en/apps/maintaining-github-apps/suspending-a-github-app-installation
[installed-apps]: https://docs.github.com/en/apps/using-github-apps/reviewing-and-modifying-installed-github-apps
[pulls-rest]: https://docs.github.com/en/rest/pulls/pulls?apiVersion=2026-03-10
[rates]: https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api?apiVersion=2026-03-10
[token-format]: https://github.blog/changelog/2026-10-02-stateless-github-app-installation-tokens-rolled-out/
[gh-env]: https://cli.github.com/manual/gh_help_environment
[gh-api]: https://cli.github.com/manual/gh_api
[gh-login]: https://cli.github.com/manual/gh_auth_login
