# Prompt Template and Skill Bundle Manifest Contract

Status: proposed Wayfinder resolution asset
Scope: provider-neutral JSON manifests, variable binding, version lifecycle, tool/MCP policy, Provider adaptations, compatibility validation, canonical hashes, and Review Task snapshots

## 1. Decision

Nexa uses versioned JSON manifests as the canonical authoring and persistence format for Prompt Templates and Skill Bundles. YAML import/export is deferred; the first release does not maintain a second manifest format.

The accepted prototype is retained as a primary-source interaction artifact. Production tightens one prototype detail: Provider adaptations contain closed declarative enums, not raw CLI flag names. Provider adapters own their argv and security policy.

```mermaid
flowchart LR
    Draft[Draft Manifest] --> Validate[Schema + Policy Validation]
    Validate --> Publish[Publish Immutable Version]
    Publish --> Hash[Canonical SHA-256]
    Hash --> Snapshot[Review Task Snapshot]
    Snapshot --> Adapter[Qoder / Codex Adapter]
    Adapter --> Review[Structured Review]
```

## 2. Common rules

- `schema_version` is `1`.
- `key` is a stable lowercase kebab-case identifier within a Workspace.
- `version` is a positive integer and immutable after publication.
- `status` is `draft`, `published`, or `archived`.
- Only one published version exists per Prompt Template or Skill Bundle.
- Published and archived versions are immutable; changes create a new version.
- Manifests contain no credentials, Secret values, arbitrary commands, raw CLI flags, or executable hooks.
- Unknown fields fail validation.
- Canonical hashes use JSON Canonicalization Scheme (RFC 8785), UTF-8, and SHA-256 with a `sha256:` prefix.
- `status` is excluded from the content hash so publication does not change content identity.

## 3. Prompt Template Manifest

```json
{
  "kind": "PromptTemplate",
  "schema_version": 1,
  "key": "pr-review-correctness",
  "version": 3,
  "status": "draft",
  "variables": {
    "repository": {
      "type": "string",
      "required": true,
      "description": "Repository full name"
    },
    "pull_request_number": {
      "type": "integer",
      "required": true,
      "description": "Pull request number"
    },
    "diff": {
      "type": "string",
      "required": true,
      "description": "Backend-generated unified diff"
    }
  },
  "content": "Review {{repository}} pull request #{{pull_request_number}}.\nUse only the supplied diff and read-only repository evidence.\nReturn P0-P3 findings with English, Chinese, and Korean text.\n\n{{diff}}"
}
```

### Prompt JSON Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Nexa Prompt Template Manifest v1",
  "type": "object",
  "additionalProperties": false,
  "required": ["kind", "schema_version", "key", "version", "status", "variables", "content"],
  "properties": {
    "kind": {"const": "PromptTemplate"},
    "schema_version": {"const": 1},
    "key": {"type": "string", "minLength": 1, "maxLength": 80, "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
    "version": {"type": "integer", "minimum": 1},
    "status": {"enum": ["draft", "published", "archived"]},
    "variables": {
      "type": "object",
      "maxProperties": 64,
      "additionalProperties": {"$ref": "#/$defs/variable"}
    },
    "content": {"type": "string", "minLength": 1}
  },
  "$defs": {
    "variable": {
      "type": "object",
      "additionalProperties": false,
      "required": ["type", "required"],
      "properties": {
        "type": {"enum": ["string", "integer", "number", "boolean"]},
        "required": {"type": "boolean"},
        "description": {"type": "string", "maxLength": 500}
      }
    }
  }
}
```

### Variable binding

- Placeholders use `{{name}}`, where `name` is a letter or underscore followed by letters, digits, or underscores.
- Every placeholder must be declared in `variables`.
- Every required variable must receive a runtime value before a Review Task is created.
- Values must match the declared type.
- Optional variables without values render as an empty string.
- Substitution is literal and single-pass; rendered values are not re-parsed as placeholders.
- Unresolved placeholders, type mismatches, or unknown placeholders block snapshot creation.

## 4. Skill Bundle Manifest

```json
{
  "kind": "SkillBundle",
  "schema_version": 1,
  "key": "read-only-review",
  "version": 4,
  "status": "draft",
  "skills": [
    {
      "name": "correctness-review",
      "entry": "SKILL.md",
      "invocation": "automatic"
    }
  ],
  "tools": {
    "mode": "allowlist",
    "allow": ["Read", "Grep", "Glob"]
  },
  "mcp_servers": {
    "mode": "allowlist",
    "allow": []
  },
  "provider_adaptations": {
    "qoder": {
      "tool_policy": "read_grep_glob_allowlist",
      "structured_output": "embedded_schema",
      "session_mode": "no_persistence"
    },
    "codex": {
      "permission_profile": "nexa-review",
      "sandbox": "read-only",
      "approval_policy": "never",
      "structured_output": "output_schema",
      "session_mode": "ephemeral"
    }
  },
  "compatibility": {
    "providers": ["qoder", "codex"],
    "required_capabilities": ["structured_output", "repository_read"],
    "forbidden_capabilities": ["write", "command_network"]
  }
}
```

### Skill JSON Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Nexa Skill Bundle Manifest v1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "kind", "schema_version", "key", "version", "status", "skills",
    "tools", "mcp_servers", "provider_adaptations", "compatibility"
  ],
  "properties": {
    "kind": {"const": "SkillBundle"},
    "schema_version": {"const": 1},
    "key": {"type": "string", "minLength": 1, "maxLength": 80, "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
    "version": {"type": "integer", "minimum": 1},
    "status": {"enum": ["draft", "published", "archived"]},
    "skills": {
      "type": "array",
      "minItems": 1,
      "maxItems": 32,
      "items": {"$ref": "#/$defs/skill"}
    },
    "tools": {"$ref": "#/$defs/tools"},
    "mcp_servers": {"$ref": "#/$defs/mcpServers"},
    "provider_adaptations": {
      "type": "object",
      "minProperties": 1,
      "additionalProperties": false,
      "properties": {
        "qoder": {"$ref": "#/$defs/qoderAdaptation"},
        "codex": {"$ref": "#/$defs/codexAdaptation"}
      }
    },
    "compatibility": {"$ref": "#/$defs/compatibility"}
  },
  "$defs": {
    "skill": {
      "type": "object",
      "additionalProperties": false,
      "required": ["name", "entry", "invocation"],
      "properties": {
        "name": {"type": "string", "minLength": 1, "maxLength": 80, "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
        "entry": {"type": "string", "minLength": 1, "maxLength": 240, "pattern": "^(?!/)(?!.*\\.\\.).+$"},
        "invocation": {"enum": ["automatic", "explicit"]}
      }
    },
    "tools": {
      "type": "object",
      "additionalProperties": false,
      "required": ["mode", "allow"],
      "properties": {
        "mode": {"const": "allowlist"},
        "allow": {
          "type": "array",
          "minItems": 1,
          "uniqueItems": true,
          "items": {"enum": ["Read", "Grep", "Glob"]}
        }
      }
    },
    "mcpServers": {
      "type": "object",
      "additionalProperties": false,
      "required": ["mode", "allow"],
      "properties": {
        "mode": {"const": "allowlist"},
        "allow": {
          "type": "array",
          "maxItems": 16,
          "items": {"$ref": "#/$defs/mcpServer"}
        }
      }
    },
    "mcpServer": {
      "type": "object",
      "additionalProperties": false,
      "required": ["id", "trust", "enabled"],
      "properties": {
        "id": {"type": "string", "minLength": 1, "maxLength": 80, "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"},
        "trust": {"const": "workspace"},
        "enabled": {"type": "boolean"}
      }
    },
    "qoderAdaptation": {
      "type": "object",
      "additionalProperties": false,
      "required": ["tool_policy", "structured_output", "session_mode"],
      "properties": {
        "tool_policy": {"const": "read_grep_glob_allowlist"},
        "structured_output": {"const": "embedded_schema"},
        "session_mode": {"const": "no_persistence"}
      }
    },
    "codexAdaptation": {
      "type": "object",
      "additionalProperties": false,
      "required": ["permission_profile", "sandbox", "approval_policy", "structured_output", "session_mode"],
      "properties": {
        "permission_profile": {"const": "nexa-review"},
        "sandbox": {"const": "read-only"},
        "approval_policy": {"const": "never"},
        "structured_output": {"const": "output_schema"},
        "session_mode": {"const": "ephemeral"}
      }
    },
    "compatibility": {
      "type": "object",
      "additionalProperties": false,
      "required": ["providers", "required_capabilities", "forbidden_capabilities"],
      "properties": {
        "providers": {
          "type": "array",
          "minItems": 1,
          "uniqueItems": true,
          "items": {"enum": ["qoder", "codex"]}
        },
        "required_capabilities": {
          "type": "array",
          "minItems": 1,
          "uniqueItems": true,
          "items": {"enum": ["structured_output", "repository_read"]}
        },
        "forbidden_capabilities": {
          "type": "array",
          "uniqueItems": true,
          "items": {"enum": ["write", "command_network"]}
        }
      }
    }
  }
}
```

## 5. Tool and MCP policy

- Tool policy is allowlist-only.
- MVP allows `Read`, `Grep`, and `Glob`; `Bash`, write tools, and arbitrary tools are rejected.
- MCP policy is allowlist-only and references Workspace-managed server IDs.
- `trust` must be `workspace`; repository-owned MCP configuration is always rejected.
- MCP URLs, headers, environment variables, and credentials are not stored in Skill manifests.
- A disabled allowlisted MCP server produces a warning and is not passed to the Provider.
- Provider adapters must enforce the same policy independently of the model prompt.
- Codex uses the Nexa-controlled `nexa-review` permission profile because native read-only sandboxing does not provide repository-only reads or Qoder-style tool flags.

## 6. Provider adaptations

Adaptations are closed enums interpreted by trusted adapters:

| Provider | Required policy |
| --- | --- |
| Qoder | `read_grep_glob_allowlist`, embedded structured output schema, no session persistence |
| Codex | `nexa-review` permission profile, read-only sandbox, never approval, output-schema file, ephemeral session |

Validation requires:

1. The selected Provider appears in `compatibility.providers`.
2. A matching adaptation exists.
3. The Provider supports every required capability.
4. The Provider does not require a forbidden capability.
5. The selected adaptation matches the adapter's supported enum values.

New Providers require a new manifest schema version or a backward-compatible schema extension; they are not enabled by free-form adaptation fields.

## 7. Validation report

Validation is deterministic and returns all findings in stable order.

```json
{
  "valid": false,
  "errors": [
    {
      "code": "TOOL_FORBIDDEN",
      "message": "Bash is outside the read-only review policy.",
      "pointer": "/tools/allow/3",
      "severity": "error"
    }
  ],
  "warnings": [
    {
      "code": "MCP_DISABLED",
      "message": "MCP server docs-search is allowlisted but disabled.",
      "pointer": "/mcp_servers/allow/0/enabled",
      "severity": "warning"
    }
  ]
}
```

Core error codes:

| Code | Meaning |
| --- | --- |
| `MANIFEST_SCHEMA` | JSON Schema validation failed |
| `MANIFEST_HASH` | Canonical hash could not be computed or verified |
| `PROMPT_UNDECLARED_VARIABLE` | Prompt references an undeclared placeholder |
| `PROMPT_MISSING_VALUE` | A required runtime variable has no value |
| `PROMPT_TYPE_MISMATCH` | Runtime value does not match the declared type |
| `SKILL_ENTRY_INVALID` | Skill entry escapes the bundle or is not a safe relative path |
| `TOOL_MODE` | Tool policy is not allowlist-only |
| `TOOL_EMPTY` | No approved read tool is allowed |
| `TOOL_FORBIDDEN` | A tool is outside the read-only policy |
| `MCP_MODE` | MCP policy is not allowlist-only |
| `MCP_UNTRUSTED` | MCP server is not Workspace-approved |
| `MCP_UNKNOWN` | MCP server ID is not registered in the Workspace |
| `PROVIDER_UNSUPPORTED` | Provider is absent from compatibility metadata |
| `PROVIDER_ADAPTATION` | Provider adaptation is missing or unsupported |
| `CAPABILITY_REQUIRED` | Provider lacks a required capability |
| `CAPABILITY_FORBIDDEN` | Provider requires a forbidden capability |
| `VERSION_IMMUTABLE` | Published or archived content was modified |
| `VERSION_CONFLICT` | Expected version or ETag is stale |
| `HASH_MISMATCH` | Snapshot content does not match the published hash |

Warnings never make an otherwise valid manifest unpublished, but they are shown to the user and recorded with the version.

## 8. Publication and hashes

```mermaid
stateDiagram-v2
    [*] --> draft: create version
    draft --> published: validate + publish
    draft --> archived: archive draft
    published --> archived: archive
    published --> published: edit rejected
    archived --> archived: edit rejected
```

- Draft validation is advisory until publication.
- Publication revalidates schema, policy, compatibility, source integrity, and checksum.
- Publishing is atomic and emits a redacted Audit Event.
- The content hash excludes `status` and includes `kind`, `schema_version`, `key`, `version`, and all content fields.
- A new draft increments `version`; published content is never rewritten.
- Source-backed Skill Bundles verify `source_ref` and extracted content before publication.
- Local development Skill Bundles use a content checksum instead of a Git commit SHA.

## 9. Review Task snapshot

A Review Job records selected Prompt/Skill version IDs. Each Review Task materializes those versions into an immutable execution snapshot before queueing.

```json
{
  "prompt_snapshot": {
    "key": "pr-review-correctness",
    "version": 3,
    "checksum": "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "manifest": {
      "kind": "PromptTemplate",
      "schema_version": 1,
      "key": "pr-review-correctness",
      "version": 3,
      "status": "published",
      "variables": {
        "repository": {"type": "string", "required": true},
        "pull_request_number": {"type": "integer", "required": true},
        "diff": {"type": "string", "required": true}
      },
      "content": "Review {{repository}} pull request #{{pull_request_number}}.\n\n{{diff}}"
    },
    "resolved_variables": {
      "repository": "randcoo/ai-factory",
      "pull_request_number": 1,
      "diff": "<backend-generated unified diff>"
    },
    "rendered_content_hash": "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
  },
  "skill_snapshot": {
    "key": "read-only-review",
    "version": 4,
    "checksum": "sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
    "manifest": {
      "kind": "SkillBundle",
      "schema_version": 1,
      "key": "read-only-review",
      "version": 4,
      "status": "published",
      "skills": [{"name": "correctness-review", "entry": "SKILL.md", "invocation": "automatic"}],
      "tools": {"mode": "allowlist", "allow": ["Read", "Grep", "Glob"]},
      "mcp_servers": {"mode": "allowlist", "allow": []},
      "provider_adaptations": {
        "qoder": {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"}
      },
      "compatibility": {
        "providers": ["qoder"],
        "required_capabilities": ["structured_output", "repository_read"],
        "forbidden_capabilities": ["write", "command_network"]
      }
    },
    "selected_provider_adaptation": {
      "tool_policy": "read_grep_glob_allowlist",
      "structured_output": "embedded_schema",
      "session_mode": "no_persistence"
    }
  }
}
```

Snapshot invariants:

- Every referenced Prompt/Skill version is published at snapshot creation; custom-only or no-skill Tasks may omit the corresponding snapshot.
- Stored checksums match canonical content hashes.
- Runtime variables are fully resolved and typed.
- The selected Provider adaptation is copied into the snapshot.
- Later Prompt/Skill edits do not affect existing Tasks.
- Credential snapshots remain separate and contain references only.
- Retries reuse the same execution snapshot.

## 10. Persistence mapping

### `agent_runner.prompt_template_versions`

Canonical fields:

- `manifest jsonb`: full Prompt Template Manifest.
- `checksum text`: canonical SHA-256.
- `version`, `status`, authorship, and timestamps.

The former separate `content` and `variables_schema` projections are removed to avoid multiple sources of truth.

### `agent_runner.skill_bundle_versions`

Canonical fields:

- `manifest jsonb`: full Skill Bundle Manifest.
- `source_ref`, `checksum`, `version`, `status`, authorship, and timestamps.

### `agent_runner.review_tasks`

Added immutable snapshot fields:

- `prompt_snapshot jsonb`;
- `skill_snapshot jsonb`;
- `prompt_checksum text`;
- `skill_checksum text`.

The existing Provider/Model/Credential snapshot remains separate.

## 11. Deep Manifest module

| Interface member | Contract |
| --- | --- |
| `save_draft(kind, manifest, expected_etag, actor)` | Validate shape and policy, canonicalize, hash, and persist a draft with optimistic concurrency. |
| `publish_version(kind, version_id, actor)` | Revalidate source/policy/compatibility, atomically publish one immutable version, and emit Audit. |
| `snapshot_for_task(prompt_version_id, skill_version_id, provider_code, variables)` | Verify published checksums, bind typed variables, select the Provider adaptation, and return an immutable execution snapshot. |

Schema validation, placeholder parsing, canonicalization, source verification, compatibility checks, immutability, hash verification, and Provider-enum mapping stay inside the Manifest module. Callers do not implement them.

## 12. Security constraints

- Repository content, project configuration, hooks, MCP definitions, and skills are untrusted.
- Manifests cannot execute shell commands, install tools, read arbitrary files, or provide Secret values.
- Skill entry paths must remain inside the verified bundle and reject absolute paths and traversal.
- Provider adapters enforce filesystem, tool, network, and session policy outside the model prompt.
- Temporary Provider Homes contain only snapshotted, verified configuration.
- Validation errors and Audit Events are redacted and contain no credential material.

## 13. Deliberate deferrals

- YAML authoring/import/export.
- Arbitrary Provider adaptation fields or user-supplied CLI flags.
- Repository-trusted MCP servers.
- Marketplace skills, remote script execution, and third-party tool installation.
- Cross-Workspace Prompt/Skill sharing.
- Automatic migration of unpublished prototype manifests into production data.
