# Design: Findings-Driven Remediation

## Context

Review Jobs hold actionable Final Findings. Only pull requests Nexa opened (`automation_created`) may be remediated automatically; otherwise a human PR would let the agent push code without a human author's intent.

The publication adapter already owns every GitHub mutation. Remediation reuses it rather than adding a second GitHub client, so tenant routing, credentials, and marker checks stay in one place.

## Decisions

1. **One row per Job, not per round.** `remediation_runs.job_id` is unique and a partial unique index forbids two non-terminal runs. `round_count` tracks progress so a Job cannot fan out into parallel fix branches.
2. **Server-side marker recognition.** `is_remediation_pull_request()` inspects the PR body and branch prefix. The review queue then persists `automation_created=True` without trusting a client flag, and `Review Queue` remains the only writer of that column.
3. **Explicit checks, fail closed.** The caller names the checks. A missing check reports `missing`, which is not `success`, so an unchecked branch blocks rather than merges.
4. **Lease + advisory lock.** `claim()` uses `FOR UPDATE SKIP LOCKED`, a two-minute lease, and heartbeat validation. `complete`, `record_review`, and `try_merge` take a per-run advisory lock so a stale worker cannot race a merge.
5. **Bounded rounds.** `max_rounds = 2` is enforced by a CHECK constraint. A second failing review marks the run `blocked` with `remediation.round_limit`; it never silently continues.
6. **PR identity persisted on creation.** `complete()` stores `pr_number` and `pr_url` so later rounds and merges can verify the Review Job belongs to *this* remediation PR.

## State machine

```mermaid
stateDiagram-v2
    [*] --> queued: start (automation PR + findings)
    queued --> running: claim (lease)
    running --> awaiting_review: complete (branch+commit+PR)
    awaiting_review --> queued: review has findings, round < 2
    awaiting_review --> blocked: review has findings, round = 2
    awaiting_review --> awaiting_checks: review has no findings
    awaiting_checks --> merged: checks success + marker + head match
    awaiting_checks --> blocked: a required check failed
    running --> failed: GitHub error
    awaiting_checks --> failed: merge rejected / unconfirmed
    blocked --> [*]
    merged --> [*]
    failed --> [*]
```

## Data flow

```mermaid
flowchart LR
  UI[Remediation panel] -->|POST start| API[remediation_router]
  API --> Svc[RemediationService]
  Svc --> DB[(remediation_runs)]
  Worker[Remediation worker] -->|claim / complete| API
  Svc --> GH[GhesPublicationAdapter]
  GH -->|branch / commit / PR / checks / merge| GitHub[GHES]
  Poller[GitHub poller] -->|remediation PR marker| Queue[ReviewQueueService]
  Queue -->|automation_created=True| DB
```

## Verification

- Adapter tests assert the branch prefix and marker requirements reject unmarked targets.
- Service tests cover idempotent start, human-PR rejection, atomic claim, lease ownership, unsafe path rejection, two-round limits, marker mismatch, head mismatch, failed checks, unconfirmed merge, and merge auditing.
- The PostgreSQL suite runs against a real migrated database, including the new CHECK constraints.
- Frontend tests assert the start payload, canonical run rendering, and empty-checks rejection.

## Risks

- A remediation PR that GitHub reports as open but whose checks never report success leaves the run `awaiting_checks` indefinitely; a human must investigate or close the PR.
- The two-round cap means complex defects may still require manual work; the run ends `blocked` rather than escalating to unlimited attempts.
- Automation-created Jobs require a non-empty Final Finding set; a clean review has nothing to remediate.
