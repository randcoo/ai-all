import { SettingsApiError } from "../../shared/api/settings";
import type {
  EffectiveFeatureFlag,
  EffectiveSetting,
  FeatureFlagMutation,
  SettingDefinition,
  SettingScope,
  SettingsApi,
  SettingsDefinitions,
  SettingsSnapshot,
} from "./types";

const definitions: SettingsDefinitions = {
  settings: [
    {
      key: "agent_runner.review.default_language",
      namespace: "agent_runner",
      scope: "workspace",
      value_type: "enum",
      default: "en",
      description: "Default language for new reviews",
      sensitivity: "public",
      restart_required: false,
      read_only: false,
      schema_version: 1,
      allowed_values: ["en", "zh", "ko"],
      inherits_global: true,
    },
    {
      key: "agent_runner.worker.reviewer_replicas",
      namespace: "agent_runner",
      scope: "global",
      value_type: "integer",
      default: 2,
      description: "Reviewer Pod replicas",
      sensitivity: "public",
      restart_required: true,
      read_only: true,
      schema_version: 1,
      allowed_values: [],
      inherits_global: false,
    },
    {
      key: "platform.ui.menu.agent_runner.visible",
      namespace: "platform",
      scope: "global",
      value_type: "boolean",
      default: true,
      description: "Show Agent Runner in platform navigation",
      sensitivity: "public",
      restart_required: false,
      read_only: false,
      schema_version: 1,
      allowed_values: [],
      inherits_global: false,
    },
    {
      key: "platform.feature.agent_runner.enabled",
      namespace: "platform",
      scope: "global",
      value_type: "boolean",
      default: true,
      description: "Enable the Agent Runner module",
      sensitivity: "public",
      restart_required: false,
      read_only: false,
      schema_version: 1,
      allowed_values: [],
      inherits_global: false,
    },
  ],
  feature_flags: [
    {
      code: "agent_runner.review.enabled",
      namespace: "agent_runner",
      default: true,
      description: "Allow Review execution",
      schema_version: 1,
    },
  ],
};

type OverrideKey = string;

function overrideKey(scope: SettingScope, workspaceId: string | null, key: string): OverrideKey {
  return `${scope}:${workspaceId ?? "global"}:${key}`;
}

export function createDemoSettingsApi(): SettingsApi {
  const settings = new Map<OverrideKey, EffectiveSetting>();
  const flags = new Map<OverrideKey, EffectiveFeatureFlag>();
  let revision = 1;

  function resolveSetting(key: string, workspaceId?: string | null): EffectiveSetting {
    const definition = definitions.settings.find((item) => item.key === key);
    if (!definition) throw new SettingsApiError({ status: 404, detail: "Setting not found" });
    const scopes: SettingScope[] = definition.scope === "workspace"
      ? ["workspace", "global"]
      : ["global"];
    for (const scope of scopes) {
      const id = scope === "workspace" ? workspaceId ?? null : null;
      const override = settings.get(overrideKey(scope, id, key));
      if (override) return structuredClone(override);
    }
    return {
      key,
      effective_value: structuredClone(definition.default),
      source: "default",
      schema_version: definition.schema_version,
      is_override: false,
      etag: '"demo-v1"',
    };
  }

  function resolveFlag(code: string, workspaceId?: string | null): EffectiveFeatureFlag {
    const definition = definitions.feature_flags.find((item) => item.code === code);
    if (!definition) throw new SettingsApiError({ status: 404, detail: "Feature Flag not found" });
    const override = flags.get(overrideKey("workspace", workspaceId ?? null, code))
      ?? flags.get(overrideKey("global", null, code));
    if (override) return structuredClone(override);
    return {
      code,
      effective_value: definition.default,
      source: "default",
      schema_version: definition.schema_version,
      is_override: false,
      etag: '"demo-v1"',
    };
  }

  function nextEtag() {
    revision += 1;
    return `"demo-v${revision}"`;
  }

  return {
    listDefinitions: async () => structuredClone(definitions),
    getSetting: async (key, workspaceId = null) => resolveSetting(key, workspaceId),
    updateSetting: async (scope, workspaceId, key, value, etag) => {
      const definition = definitions.settings.find((item) => item.key === key);
      const current = resolveSetting(key, workspaceId);
      if (!definition || definition.scope !== scope) {
        throw new SettingsApiError({ status: 404, detail: "Setting not found for this scope" });
      }
      if (current.etag !== etag) {
        throw new SettingsApiError({ status: 409, detail: "This Setting changed. Refresh before retrying." });
      }
      const updated: EffectiveSetting = {
        key,
        effective_value: structuredClone(value),
        source: scope,
        schema_version: definition.schema_version,
        is_override: true,
        etag: nextEtag(),
      };
      settings.set(overrideKey(scope, scope === "workspace" ? workspaceId : null, key), updated);
      return structuredClone(updated);
    },
    deleteSetting: async (scope, workspaceId, key, etag) => {
      const current = resolveSetting(key, workspaceId);
      const id = overrideKey(scope, scope === "workspace" ? workspaceId : null, key);
      if (!settings.has(id)) throw new SettingsApiError({ status: 404, detail: "Setting override not found" });
      if (current.etag !== etag) {
        throw new SettingsApiError({ status: 409, detail: "This Setting changed. Refresh before retrying." });
      }
      settings.delete(id);
      return resolveSetting(key, workspaceId);
    },
    listFeatureFlags: async (workspaceId = null) => definitions.feature_flags.map((flag) => resolveFlag(flag.code, workspaceId)),
    setFlag: async (code, mutation: FeatureFlagMutation, etag) => {
      const current = resolveFlag(code, mutation.workspace_id);
      if (current.etag !== etag) {
        throw new SettingsApiError({ status: 409, detail: "This Feature Flag changed. Refresh before retrying." });
      }
      const definition = definitions.feature_flags.find((flag) => flag.code === code)!;
      const updated: EffectiveFeatureFlag = {
        code,
        effective_value: mutation.enabled,
        source: mutation.scope,
        schema_version: definition.schema_version,
        is_override: true,
        etag: nextEtag(),
      };
      flags.set(overrideKey(mutation.scope, mutation.workspace_id, code), updated);
      return structuredClone(updated);
    },
    createSnapshot: async (workspaceId, keys): Promise<SettingsSnapshot> => ({
      workspace_id: workspaceId,
      settings: definitions.settings.filter((setting) => !keys || keys.includes(setting.key)).map((setting) => resolveSetting(setting.key, workspaceId)),
      feature_flags: definitions.feature_flags.map((flag) => resolveFlag(flag.code, workspaceId)),
      created_at: new Date().toISOString(),
    }),
  };
}
