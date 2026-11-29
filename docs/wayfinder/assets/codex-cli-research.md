# Codex CLI capabilities for a read-only PR Review Provider

Checked **2026-11-29** against current official Codex documentation and the first-party [`openai/codex` source](https://github.com/openai/codex/tree/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df) at commit `8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df`. The latest published CLI release found was [`rust-v0.172.0`](https://github.com/openai/codex/releases/tag/rust-v0.172.0) (2026-11-24). This is fact-finding, not a provider-selection decision.

Nexa's baseline is [`backend/app/modules/agent_runner/tasks.py`](../../../backend/app/modules/agent_runner/tasks.py): Qoder runs non-interactively, receives the complete backend-generated PR diff on stdin, may use only `Read`, `Grep`, and `Glob`, returns a JSON envelope whose `result` is schema-constrained JSON, and is bounded by a process-group timeout. Repository content is untrusted and results remain subject to human approval ([repository constraints](../../../AGENTS.md)).

## Bottom line

- **Transport fit is good:** `codex exec` supports stdin prompts, JSONL events, an output JSON Schema, a final-message file, explicit model selection, and ephemeral sessions. It can produce the existing [`StructuredPullRequestReview`](../../../backend/app/modules/agent_runner/review_schema.json) shape ([non-interactive docs][noninteractive], [exec CLI source][src-exec-cli]).
- **Safety parity is not automatic:** current Codex has no public `--tools Read,Grep,Glob` equivalent. Native repository inspection uses command execution, while `--sandbox read-only` prevents writes but still grants full-disk read access. Nexa needs a custom permission profile or an external sandbox, plus an explicit decision about shell access ([permissions docs][permissions], [tool registry source][src-tools], [filesystem policy source][src-permissions]).
- **Automation should use API-key auth:** inject `CODEX_API_KEY` only for the Codex invocation and isolate `CODEX_HOME`. ChatGPT account auth is supported, but official CI guidance recommends API keys for automation ([auth docs][auth], [CI auth docs][auth-ci], [non-interactive docs][noninteractive]).
- **Do not use the built-in review operation as a drop-in:** `codex exec review` selects local uncommitted/base/commit/custom review targets, and its current review path does not apply the user-turn `--output-schema`. Use `codex exec` with Nexa's fixed prompt and schema ([review CLI source][src-review], [developer commands][commands]).

## Comparison with the existing Qoder integration

| Concern | Current `tasks.py` behavior | Codex implementation impact |
| --- | --- | --- |
| Invocation | `qoder --print --output-format json ... -`; prompt and diff on stdin; fixed argv | Use `codex exec --json --ephemeral -C <repo> ... -`; keep fixed argv and stdin ([Qoder command][qoder-tasks], [exec CLI][src-exec-cli]). |
| Auth/config | `QODER_CONFIG_DIR`; Qoder credential environment | No `--config-dir`; set an absolute, existing `CODEX_HOME`. Prefer per-invocation `CODEX_API_KEY`; remove Qoder, GitHub, and Nexa secrets from the child environment ([Qoder environment][qoder-tasks], [config docs][config-advanced], [auth source][src-auth-manager]). |
| Model | Optional `QODER_MODEL` becomes `--model` | `--model/-m` selects the model; `-c model_reasoning_effort="..."` or config sets effort. Pin both for reproducible reviews ([Qoder command][qoder-tasks], [model docs][models], [config reference][config-reference]). |
| Structured output | One JSON envelope; `_extract_qoder_result()` reads textual `result`; schema is embedded in the prompt | `--json` is a JSONL event stream, not one envelope. Use `--output-schema <file>` plus `--output-last-message/-o <file>`; parse the file with the existing Pydantic validator ([Qoder extraction][qoder-tasks], [non-interactive docs][noninteractive], [schema plumbing][src-output-schema]). |
| Tool restrictions | `--tools Read,Grep,Glob`, `--allowed-tools`, trusted `PreToolUse` path guard, and symlink validation | No equivalent tool allowlist. Use a custom read-only permission profile/external sandbox; optionally disable shell tools, but then native repo inspection is unavailable. Keep symlink validation ([Qoder command][qoder-tasks], [path guard][qoder-tasks], [tool registry][src-tools]). |
| Sessions/limits | `--no-session-persistence`, `QODER_MAX_TURNS`, and backend timeout | Use `--ephemeral`. Current `codex exec` exposes no `--max-turns`; retain the backend process-group timeout ([Qoder command][qoder-tasks], [exec CLI][src-exec-cli], [command runner][qoder-tasks]). |
| Diff generation | Backend runs fixed `git diff --no-ext-diff --no-textconv ... origin/<base>...HEAD` | Preserve this. Do not delegate diff construction to the model, even if shell execution is allowed ([diff implementation][qoder-tasks]). |

## 1. Non-interactive execution and structured output

- `codex exec [OPTIONS] [PROMPT]` is the script/CI entry point. With no positional prompt, piped stdin is read; `-` explicitly forces stdin. If both a prompt and piped stdin are present, stdin is appended as context. Use `-` for Nexa's complete prompt-plus-diff payload ([non-interactive docs][noninteractive], [exec CLI][src-exec-cli]).
- Default stdout is the final agent message. `--json` changes stdout to one JSON event per line, including thread/turn/item lifecycle and errors; it is **not** a single JSON document. `-o/--output-last-message` writes the final message to a backend-chosen file and is the simplest result channel ([non-interactive docs][noninteractive], [exec output contract][src-exec-lib], [JSONL processor][src-jsonl]).
- `--output-schema <FILE>` constrains the **final assistant message** with JSON Schema. The CLI reads and JSON-parses the file, then sends it as the turn's output schema; the Responses API request uses strict schema formatting. This does not replace Nexa's parsing and Pydantic validation, and custom providers/models must be tested for support ([non-interactive docs][noninteractive], [schema loader][src-exec-lib], [strict request format][src-output-schema], [existing validator][qoder-schema]).
- `--ephemeral` avoids persisted session files. It is the closest match to Qoder's `--no-session-persistence`, but Nexa should still isolate Codex state per worker/job to avoid auth, log, or cache collisions ([exec CLI][src-exec-cli], [config state][src-config]).
- There is no current `codex exec --max-turns` flag. Keep `COMMAND_TIMEOUT_SECONDS`, `start_new_session=True`, and process-group termination; optionally consume JSONL incrementally rather than buffering an unbounded event stream ([exec CLI][src-exec-cli], [command runner][qoder-tasks]).

## 2. Authentication and model selection

- Codex supports **Sign in with ChatGPT** for subscription access and **API key** authentication for usage-based access. For unattended Nexa workers, use an API key; do not start a browser/device login in a job ([auth docs][auth], [CI auth docs][auth-ci]).
- `CODEX_API_KEY` is the documented non-interactive runtime variable and takes precedence over other auth when enabled. `codex login --with-api-key` reads a key from stdin and stores it, but persisting login state is unnecessary for an API-key worker ([non-interactive docs][noninteractive], [login CLI][src-login-cli], [auth precedence][src-auth-manager]).
- File-based auth is `$CODEX_HOME/auth.json`; current configuration also supports keyring/auto storage. If ChatGPT account auth is ever used in CI, mount a narrowly scoped `auth.json`, protect the directory as `0700`, and treat refresh tokens as long-lived secrets. Official guidance still says API keys are the right automation method ([auth docs][auth], [CI auth docs][auth-ci], [auth storage source][src-auth-storage]).
- Select the model explicitly with `--model/-m`; configure reasoning with `-c model_reasoning_effort="..."`, `config.toml`, or a `--profile`. Model availability and structured-output support depend on the selected auth/provider, so pin a tested model slug rather than relying on a changing default ([models docs][models], [config reference][config-reference], [shared CLI options][src-shared-options]).

## 3. Configuration directories and trust

- `CODEX_HOME` defaults to `~/.codex`. If the environment variable is set, it must name an existing directory and is canonicalized; Nexa must create it before launching Codex. Common contents include `config.toml`, `auth.json`, logs, sessions/state, and skills ([advanced config][config-advanced], [home resolution source][src-home], [config source][src-config]).
- `--profile/-p <name>` layers `$CODEX_HOME/<name>.config.toml` over the base user config. Security-critical settings should live in a Nexa-controlled home/profile, not in a reviewed repository ([advanced config][config-advanced], [shared CLI options][src-shared-options]).
- Project overrides live in `.codex/config.toml` from the project root to the working directory, with nearer files taking precedence, and load only for trusted projects. Local `codex exec`/`codex review` also load project-defined MCP servers only for trusted projects. Do not pass `--trust` for arbitrary PR content ([config basics][config-basic], [non-interactive docs][noninteractive], [project loader source][src-project-loader]).
- `--ignore-user-config` skips `$CODEX_HOME/config.toml` but auth still uses `CODEX_HOME`; `--ignore-rules` skips user and project execpolicy rules. These are not substitutes for a controlled config, and `--ignore-rules` would remove a controlled user rule file too ([exec CLI][src-exec-cli], [non-interactive docs][noninteractive], [rules docs][rules]).

## 4. Read-only tool restrictions and sandboxing

- Sandbox modes are `read-only` (the default), `workspace-write`, and `danger-full-access`. `read-only` blocks edits and restricts network for spawned commands; it does **not** mean "no shell." `--approve-for-me` selects `workspace-write`, and `--dangerously-bypass-approvals-and-sandbox` removes the sandbox; neither is appropriate here ([sandbox docs][sandbox], [security docs][security], [shared CLI options][src-shared-options]).
- In non-interactive mode, human approval requests are immediately rejected. Set `-c approval_policy="never"` explicitly so commands that need escalation fail instead of attempting an interactive approval. The current `-a/--ask-for-approval` flag belongs to the interactive TUI, not `codex exec` ([approval warning source][src-approval-warning], [interactive CLI source][src-tui-cli], [config override syntax][src-config-override]).
- **Important gap:** the built-in `:read-only` profile is implemented as `Root = Read`, so it permits reads anywhere the process user can read, including files outside the checkout. It is insufficient for Nexa's repository-root-only policy. Define a custom profile that denies root access and grants read only to the workspace and minimal runtime paths; do not mix legacy `sandbox_mode` with named permission profiles ([permissions docs][permissions], [filesystem policy source][src-permissions], [profile source][src-profile-models]).

Illustrative controlled `config.toml` profile:

```toml
default_permissions = "nexa-review"
approval_policy = "never"

[permissions.nexa-review.filesystem]
":root" = "deny"
":minimal" = "read"
":workspace_roots" = "read"

[permissions.nexa-review.network]
enabled = false
```

This profile limits model-spawned commands, not Codex's own HTTPS connection to the model API. Keep provider egress available while denying command network access ([permissions docs][permissions], [sandbox docs][sandbox]).

- Current native tools expose `exec_command`/`write_stdin` for shell work and `apply_patch` for edits; there are no Qoder-style dedicated `Read`/`Grep`/`Glob` tools in the current registry. `--disable shell_tool` removes command execution (and `unified_exec`/`code_mode` can be disabled as defense in depth), but then Codex cannot inspect the checkout beyond injected context. Exact no-shell parity therefore requires preloading required files/diff or supplying vetted read-only tools; otherwise retain sandboxed shell and constrain it with the custom profile plus a controlled execpolicy allowlist ([tool registry source][src-tools], [feature source][src-features], [rules docs][rules]).
- Codex supports `PreToolUse` hooks, but official docs warn that hook errors, timeouts, or malformed responses can allow the tool call to continue. Hooks are defense in depth, not the primary boundary; the OS sandbox/custom profile must carry the security guarantee ([hooks docs][hooks]).
- Preserve Nexa's fixed backend Git diff, repository symlink-escape check, minimal child environment, and process-group timeout. Never pass GitHub/Qoder credentials to Codex, and do not log raw prompts, auth, or full JSONL tool output ([Qoder implementation][qoder-tasks], [repository constraints][repo-constraints]).

## 5. Skills

- A skill is a directory containing `SKILL.md` with YAML front matter (`name` and `description`) plus optional resources/scripts. Codex discovers repository `.agents/skills` from the working directory up to the project root, user skills from `~/.agents/skills` and the legacy `$CODEX_HOME/skills`, admin skills from `/etc/codex/skills`, and system/bundled skills ([skills docs][skills], [skill roots source][src-skills-roots], [skill parser source][src-skills-parser]).
- Skills can be invoked explicitly as `$skill-name` and can also be selected implicitly when their descriptions match. There is no separate exec-only skill flag; the normal skill service is available to non-interactive sessions ([skills docs][skills], [customization docs][skills-plugins], [mention parser source][src-skills-mentions], [session skills source][src-skills-session]).
- `[[skills.config]]` entries enable/disable a skill by `name` or exact `path`; `[skills.bundled] enabled = false` disables bundled skills. A skill can also disallow implicit invocation through its policy. Restart/new runs are required for config changes ([skills docs][skills], [skills config source][src-skills-config], [skill policy source][src-skills-model]).
- **Security constraint:** a fresh `CODEX_HOME` does not remove `.agents/skills` from an untrusted checkout. Do not treat repository skills as trusted Nexa policy, do not allow untrusted skill scripts, and either sanitize those paths in the temporary checkout or explicitly disable unapproved skills. A Nexa-owned review skill should live in the controlled Codex home and be explicitly invoked if used ([skill roots source][src-skills-roots], [skills config source][src-skills-config], [repository constraints][repo-constraints]).

## Concise implementation constraints

1. Use `codex exec`, not `codex review`, and keep Nexa's existing fixed prompt, severity rules, translations, and output schema.
2. Create a dedicated absolute `CODEX_HOME` with `0700`; prefer per-job isolation for credential, auth-refresh, log, and state separation.
3. Inject `CODEX_API_KEY` only into the child environment. Remove GitHub, Qoder, Nexa API/webhook secrets, and unrelated provider credentials.
4. Pin `--model` and reasoning effort; smoke-test the chosen auth/model/provider with `--output-schema`.
5. Use `--json` only for sanitized diagnostics and `--output-last-message` for the result. Never call `json.loads()` on the whole stdout stream.
6. Parse the final file with `parse_structured_review()`/Pydantic, enforce size/path/side/severity rules, and save only `pending` findings.
7. Enforce no writes and no command network access with a custom permission profile or external sandbox. Do not rely on `--sandbox read-only` for repository-only reads.
8. Decide explicitly between exact no-shell operation (preloaded context or vetted read-only tools) and sandboxed shell with a controlled execpolicy. Current CLI flags cannot reproduce Qoder's `Read,Grep,Glob` allowlist while retaining native repo inspection.
9. Keep backend-generated diff, symlink validation, process-group timeout, and secret-safe error handling. There is no CLI max-turns substitute.
10. Do not trust PR repositories, project config, MCP servers, hooks, or skills. Preserve the human approval/publication gate.

## Sources

### Official documentation

- [Non-interactive mode][noninteractive]
- [Authentication][auth] and [CI/CD account auth][auth-ci]
- [Models][models], [configuration basics][config-basic], [advanced configuration][config-advanced], and [configuration reference][config-reference]
- [Sandbox][sandbox], [permissions][permissions], and [agent approvals/security][security]
- [Skills][skills], [Skills & Plugins][skills-plugins], [hooks][hooks], and [rules][rules]
- [Developer commands][commands]

### First-party source at `8b2a4a4`

- [Exec CLI][src-exec-cli], [shared options][src-shared-options], [exec runtime/output][src-exec-lib], [JSONL events][src-jsonl], and [approval behavior][src-approval-warning]
- [Config overrides][src-config-override], [config model][src-config], [home resolution][src-home], and [project config loading][src-project-loader]
- [Login CLI][src-login-cli], [auth precedence][src-auth-manager], and [auth storage][src-auth-storage]
- [Filesystem permissions][src-permissions], [permission profiles][src-profile-models], [tool registry][src-tools], and [feature defaults][src-features]
- [Output-schema request format][src-output-schema]
- [Skill roots][src-skills-roots], [skill configuration][src-skills-config], [skill parser][src-skills-parser], [skill policy][src-skills-model], [skill mentions][src-skills-mentions], and [session skills][src-skills-session]
- [Review operation][src-review] and [interactive approval CLI][src-tui-cli]

[qoder-tasks]: ../../../backend/app/modules/agent_runner/tasks.py
[qoder-schema]: ../../../backend/app/modules/agent_runner/review_schema.json
[repo-constraints]: ../../../AGENTS.md
[noninteractive]: https://developers.openai.com/codex/noninteractive
[auth]: https://developers.openai.com/codex/auth
[auth-ci]: https://developers.openai.com/codex/auth/ci-cd-auth
[models]: https://developers.openai.com/codex/models
[config-basic]: https://developers.openai.com/codex/config-basic
[config-advanced]: https://developers.openai.com/codex/config-advanced
[config-reference]: https://developers.openai.com/codex/config-reference
[sandbox]: https://developers.openai.com/codex/sandbox
[permissions]: https://developers.openai.com/codex/permissions
[security]: https://developers.openai.com/codex/agent-approvals-security
[skills]: https://developers.openai.com/codex/skills
[skills-plugins]: https://developers.openai.com/codex/skills-and-plugins
[hooks]: https://developers.openai.com/codex/hooks
[rules]: https://developers.openai.com/codex/agent-configuration/rules
[commands]: https://developers.openai.com/codex/developer-commands
[src-exec-cli]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/exec/src/cli.rs
[src-shared-options]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/utils/cli/src/shared_options.rs
[src-exec-lib]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/exec/src/lib.rs
[src-jsonl]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/exec/src/event_processor_with_jsonl_output.rs
[src-output-schema]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/codex-api/src/common.rs
[src-approval-warning]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/exec/src/approval_warning.rs
[src-tui-cli]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/tui/src/cli.rs
[src-config-override]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/utils/cli/src/config_override.rs
[src-config]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/config/mod.rs
[src-home]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/utils/home-dir/src/lib.rs
[src-project-loader]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/config/src/loader/local.rs
[src-login-cli]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/cli/src/main.rs
[src-auth-manager]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/login/src/auth/manager.rs
[src-auth-storage]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/login/src/auth/storage.rs
[src-permissions]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/protocol/src/permissions.rs
[src-profile-models]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/protocol/src/models.rs
[src-tools]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/tools/spec_plan.rs
[src-features]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/features/src/lib.rs
[src-skills-roots]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/ext/skills/src/host_roots.rs
[src-skills-config]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/config/src/skills_config.rs
[src-skills-parser]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/skills/src/parser.rs
[src-skills-model]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/skills/src/model.rs
[src-skills-mentions]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/skills/src/mentions.rs
[src-skills-session]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/skills.rs
[src-review]: https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/exec/src/lib.rs#L2715-L2743
