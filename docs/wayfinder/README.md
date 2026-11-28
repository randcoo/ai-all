# Wayfinder Local Tracker

This directory is the local Markdown issue tracker for the current Wayfinder effort. It is used because no external issue tracker was configured.

## Conventions

- The map is [`map.md`](map.md) and carries `wayfinder:map`.
- Decision tickets live in [`tickets/`](tickets/) and carry one `wayfinder:<type>` label.
- Every ticket declares its parent map, status, assignee, and `blocked_by` ticket slugs in YAML front matter.
- Local Markdown has no native dependency graph, so `blocked_by` is the blocking convention.
- An open ticket with no assignee is unclaimed. Assigning `assignee` is the claim.
- A ticket resolves only through a live human exchange when its type is HITL. Research tickets may be resolved by an agent.
- The answer is recorded in a `## Resolution` section, then the ticket status becomes `closed`.
- The map indexes closed tickets by name and one-line gist; it does not duplicate ticket detail.

```mermaid
flowchart LR
    Map[Wayfinder Map] --> T1[Unblocked Ticket]
    Map --> T2[Blocked Ticket]
    T1 -->|resolve + close| Decision[Decision Index]
    T2 -->|blocked_by closes| Frontier[Frontier]
    Frontier --> T1
```

## Labels

| Label | Meaning |
| --- | --- |
| `wayfinder:map` | Canonical map issue |
| `wayfinder:research` | AFK external or local fact-finding |
| `wayfinder:prototype` | HITL concrete artifact for reaction |
| `wayfinder:grilling` | HITL decision conversation |
| `wayfinder:task` | Manual prerequisite work |

## Status and claiming

```yaml
status: open
assignee: null
blocked_by: []
```

To claim a ticket, set `assignee` to the developer or agent name before doing any work. To resolve it, add the resolution, set `status: closed`, clear the assignee, and update the map index.

## Frontier query

The frontier is every ticket where:

- `status: open`
- `assignee: null`
- every slug in `blocked_by` points to a closed ticket

The map deliberately does not list open tickets. Read ticket front matter to compute the current frontier.
