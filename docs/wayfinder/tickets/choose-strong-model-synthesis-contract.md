---
title: "Choose strong-model synthesis and validation contract"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-review-task-and-aggregation-model
  - choose-provider-credential-lifecycle
  - research-codex-cli-capabilities
---

## Question

What exact input/output Schema should the strong model use to validate, merge, rewrite, reject, or re-review raw Task Findings? Decide Provider selection, source attribution, conflict handling, new-finding evidence, retry limits, invalid-output recovery, and human-review fallback.

## Resolution

The strong-model Synthesis contract is resolved as follows:

- Each Workspace may select a Qoder or Codex Synthesis Model Profile; the Review Job creator's Provider Credential and Prompt version are snapshotted into the Run.
- Input and output use versioned JSON contracts bound to Job ID and Head SHA. Input includes the complete diff, Task summaries, raw Findings, fingerprint clusters, source excerpts, and Review policy.
- Output contains a summary, per-source decisions, Final Findings, confidence, evidence, and required English/Chinese/Korean content.
- Fingerprint clusters are the default merge boundary. Cross-cluster merges require evidence and human review.
- New Synthesis findings require source excerpts, an explanation, and `needs_human_review=true`.
- Severity may change only with rationale; every source receives exactly one decision.
- Deterministic validation covers IDs, lineage, uniqueness, taxonomy, location, translations, confidence, evidence, and decision consistency.
- One repair retry is allowed for repairable output errors; Provider transient failures use the standard three-attempt policy.
- Failure preserves raw Task Findings and marks the Job `partial_failed`.
- A human may enable Manual Synthesis and create Final Findings without bypassing approval or publication controls.
- Audit metadata includes Provider, Model, Prompt, Credential snapshot, hashes, latency, retries, and token usage without Secret values.

Full design: [Strong-Model Synthesis and Validation Contract](../assets/synthesis-contract-design.md).
