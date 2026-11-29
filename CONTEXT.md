# Nexa Domain Context

Nexa is an extensible intelligent-assistant platform. This context defines the shared language for Agent Runner configuration, review execution, and future workspace capabilities.

## Language

**Workspace**:
A persistent configuration and membership boundary that groups repositories, providers, prompts, and review policy.
_Avoid_: Account, tenant, project

**Repository**:
A GitHub code source identified by an `owner/repo` slug and attached to a Workspace.
_Avoid_: Repo, project, work

**Review Job**:
One execution of a pull-request review, including its request snapshot, status, result, findings, and publication state.
_Avoid_: Work, task, review run

**Review Attempt**:
One recorded execution attempt of a Review Job by a Worker, including its outcome and error.
_Avoid_: Retry, run, worker session

**Publication Attempt**:
One recorded attempt to publish a Finding to GitHub, including language, outcome, and GitHub metadata.
_Avoid_: Comment retry, publish run

**Queue Claim**:
The atomic transition that assigns an eligible Review Job or approved Finding to a Worker or Publisher and creates its Attempt record.
_Avoid_: Lock, reservation, dequeue

**Error Class**:
The transient or permanent classification that determines whether a failed Review Attempt may be retried automatically.
_Avoid_: Retry type, failure kind, error severity

**GitHub Installation**:
A GitHub App installation that grants Nexa access to a user or organization's repositories and can be bound to one or more Workspaces.
_Avoid_: GitHub account, connection, token

**GitHub Enterprise Instance**:
The configured GitHub Enterprise Server host that owns App registration, API endpoints, Git access, and CLI identity.
_Avoid_: GitHub host, enterprise server, GHE

**Workspace GitHub Binding**:
The authorized relationship between a Workspace and a GitHub Installation, including primary status and synchronization state.
_Avoid_: Installation link, workspace connection, repository binding

**Service Account Connection**:
A Workspace-owned GitHub identity used for PAT fallback when GitHub App installation is unavailable.
_Avoid_: Service account, PAT, fallback token

**Repository Registration**:
A Workspace-owned record that selects a GitHub repository for Review and identifies the Installation or Service Account Connection used for access.
_Avoid_: Repo, project, work

**Webhook Delivery**:
One signed GitHub event delivery identified by its unique delivery ID and processed at most once for routing and idempotency.
_Avoid_: Webhook event, notification, payload

**CLI Sync Run**:
One supplemental GitHub CLI synchronization attempt using an Installation-scoped or Service Account identity.
_Avoid_: Poll, reconciliation, refresh

**Review Plan**:
A Workspace configuration that defines the ordered set of specialized Review Tasks to create for a Review Job.
_Avoid_: Reviewer list, workflow, pipeline

**Review Plan Item**:
One role/model/prompt/skill combination within a Review Plan, including whether it is required and its scheduling order.
_Avoid_: Reviewer config, task template, stage

**Issue Catalog**:
The extensible reference taxonomy used to classify Task Findings and Final Findings.
_Avoid_: Category list, finding type enum, taxonomy table

**Finding Source**:
The lineage link between a Final Finding and a Task Finding, including the Synthesis decision made about that source.
_Avoid_: Reference, citation, origin

**Review Task**:
One specialized execution within a Review Job, using a specific Worker Profile, Provider, Model, Prompt, and Skill Bundle.
_Avoid_: Sub-job, reviewer run, work item

**Task Finding**:
A raw review opinion produced by one Review Task and retained with its source model and profile.
_Avoid_: Raw comment, model output, draft finding

**Synthesis Run**:
One strong-model validation and re-review over the Task Findings of a Review Job.
_Avoid_: Aggregation, final review, merge run

**Conflict Cluster**:
A deterministic group of Task Findings that share a review fingerprint and require comparison before a Final Finding is decided.
_Avoid_: Duplicate group, finding bucket

**Synthesis Decision**:
The recorded outcome of accepting, merging, rewriting, rejecting, or escalating one Task Finding during a Synthesis Run.
_Avoid_: Review vote, model label

**Manual Synthesis**:
A human-authored Final Finding workflow used when strong-model Synthesis cannot complete.
_Avoid_: Automatic fallback, raw review, final review

**Final Finding**:
A merged, accepted, rewritten, or new review opinion presented for human approval after Synthesis.
_Avoid_: Aggregate finding, published comment, task finding

**Worker**:
A Kubernetes Reviewer process or Pod that claims Review Tasks from PostgreSQL and executes them one at a time.
_Avoid_: Reviewer, agent instance, thread profile

**Provider**:
An external review engine integration, such as Qoder or Codex, selected through configuration.
_Avoid_: Model vendor, AI service

**Provider Credential**:
A user-owned reference to the secret material required to use a Provider, never the raw secret value itself.
_Avoid_: API key, token, provider config

**Credential Version**:
One immutable encrypted generation of a Provider Credential, with its own lifecycle status and cryptographic metadata.
_Avoid_: Token version, key rotation, credential copy

**Credential Envelope**:
The encrypted Secret, wrapped data-encryption key, nonce, and binding metadata required to decrypt one Credential Version.
_Avoid_: Secret blob, token payload

**Temporary Provider Home**:
A task-scoped, short-lived directory containing the minimum Provider configuration and state required for one execution.
_Avoid_: Config directory, workspace, session folder

**Credential Key Registry**:
The non-secret metadata registry for KEK references, versions, status, and recovery information.
_Avoid_: Key store, secret registry, vault

**Model Profile**:
A named provider-and-model configuration that can be selected or overridden for review execution.
_Avoid_: Model, engine, worker type

**User**:
A person who authenticates to Nexa and accesses one or more Workspaces through Membership.
_Avoid_: Account, owner, reviewer

**Membership**:
The relationship between a User and a Workspace, including the Role granted in that Workspace.
_Avoid_: Seat, team member, permission

**Role**:
A named authorization level inside a Workspace, such as Owner, Admin, or Member.
_Avoid_: Group, access level, tier

**GitHub Connection**:
A reusable GitHub identity or installation reference that supplies repository access and webhook events without storing raw credentials in domain records.
_Avoid_: GitHub account, token, gh login

**Skill Bundle**:
A versioned set of review instructions, tool or MCP configuration, and provider adaptations assigned to a Workspace default or Review Job snapshot.
_Avoid_: Plugin, prompt, worker profile

**Skill Bundle Manifest**:
The provider-neutral, versioned definition of a Skill Bundle's skills, tool/MCP policy, Provider adaptations, and compatibility.
_Avoid_: Plugin config, tool list

**Prompt Template**:
A named, versioned set of review instructions and variables that can be published as a Workspace default or snapshotted by a Review Job.
_Avoid_: Prompt, system message, instruction set

**Prompt Template Manifest**:
The provider-neutral, versioned definition of a Prompt Template's variables and instructions.
_Avoid_: Prompt file, template config

**Provider Adaptation**:
A closed set of Provider-specific declarative settings derived from a Skill Bundle Manifest.
_Avoid_: CLI flags, provider config

**Manifest Snapshot**:
An immutable copy of published Prompt and/or Skill manifests, resolved variables, and the selected Provider adaptation attached to a Review Task.
_Avoid_: Config copy, template instance

**Worker Profile**:
Persisted Workspace configuration for a bounded Worker pool, including capacity, defaults, and enabled state; it is not a running thread instance.
_Avoid_: Worker, reviewer, agent instance

**Setting**:
A named configuration value with a defined scope, typed schema, and schema version.
_Avoid_: Config, option, preference

**Setting Definition**:
The code-registered metadata that gives a Setting Key its type, scope, default, validation schema, and UI presentation.
_Avoid_: Setting schema, config descriptor, form definition

**Setting Override**:
A stored Global or Workspace value that replaces a lower-precedence Setting value.
_Avoid_: Config value, user preference

**Effective Setting**:
The validated value produced by resolving Workspace override, Global override, and Registry default.
_Avoid_: Final config, merged setting

**Managed Tool Runtime**:
A globally managed external CLI binary installed from approved sources, verified before activation, and shared by Workspaces.
_Avoid_: Plugin, dependency, toolchain

**Tool Installation**:
One recorded attempt to install, update, or roll back a Managed Tool Runtime version.
_Avoid_: Download, package install, upgrade

**User Tool Preference**:
A user-owned choice to enable or disable a Managed Tool Runtime, select a preferred installed version, and control automatic updates without changing the shared binary pool.
_Avoid_: User setting, tool config, installation

**Feature Flag**:
A controlled capability switch whose state and rollout reason are stored in Nexa Settings.
_Avoid_: Toggle, environment variable, kill switch

**Migration Owner**:
The database role that owns the Nexa schemas and is allowed to execute versioned schema and seed migrations.
_Avoid_: Migration user, DDL role, database admin

**Runtime Role**:
The least-privilege database role used by API and Reviewer processes for business data access without DDL rights.
_Avoid_: App role, service role, database user

**Retention Role**:
The dedicated database role allowed to delete expired Audit Events without modifying business data.
_Avoid_: Cleanup role, audit admin, purge user

**Migration Run**:
One controlled execution of database migrations against a specific environment and target revision.
_Avoid_: Deployment, schema update, migration job

**Schema Baseline**:
The verified initial PostgreSQL schema, constraints, indexes, seed data, and privileges created from an empty database.
_Avoid_: Initial migration, schema dump, database template

**Audit Event**:
An immutable, redacted record of a security- or configuration-relevant action, scoped to an actor, target, and optional Workspace.
_Avoid_: Log, history row, trace

**Configuration Scope**:
The level at which a setting applies: global default, Workspace override, or Review Job snapshot.
_Avoid_: Environment, profile, tier
