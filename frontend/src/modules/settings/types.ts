export type SettingScope = "global" | "workspace";
export type SettingValueType =
  | "boolean"
  | "integer"
  | "string"
  | "enum"
  | "object"
  | "duration"
  | "resource_reference";

export interface SettingDefinition {
  key: string;
  namespace: string;
  scope: SettingScope;
  value_type: SettingValueType;
  default: unknown;
  description: string;
  sensitivity: "public" | "internal" | "secret-reference";
  restart_required: boolean;
  read_only: boolean;
  schema_version: number;
  allowed_values: unknown[];
  inherits_global: boolean;
}

export interface FeatureFlagDefinition {
  code: string;
  namespace: string;
  default: boolean;
  description: string;
  schema_version: number;
}

export interface EffectiveSetting {
  key: string;
  effective_value: unknown;
  source: SettingScope | "default";
  schema_version: number;
  is_override: boolean;
  etag: string;
}

export interface EffectiveFeatureFlag {
  code: string;
  effective_value: boolean;
  source: SettingScope | "default";
  schema_version: number;
  is_override: boolean;
  etag: string;
}

export interface SettingsDefinitions {
  settings: SettingDefinition[];
  feature_flags: FeatureFlagDefinition[];
}

export interface SettingsSnapshot {
  workspace_id: string;
  settings: EffectiveSetting[];
  feature_flags: EffectiveFeatureFlag[];
  created_at: string;
}

export interface FeatureFlagMutation {
  scope: SettingScope;
  workspace_id: string | null;
  enabled: boolean;
  reason: string;
}

export interface SettingsApi {
  listDefinitions(): Promise<SettingsDefinitions>;
  getSetting(key: string, workspaceId?: string | null): Promise<EffectiveSetting>;
  updateSetting(
    scope: SettingScope,
    workspaceId: string | null,
    key: string,
    value: unknown,
    etag: string,
  ): Promise<EffectiveSetting>;
  deleteSetting(
    scope: SettingScope,
    workspaceId: string | null,
    key: string,
    etag: string,
  ): Promise<EffectiveSetting>;
  listFeatureFlags(workspaceId?: string | null): Promise<EffectiveFeatureFlag[]>;
  setFlag(
    code: string,
    mutation: FeatureFlagMutation,
    etag: string,
  ): Promise<EffectiveFeatureFlag>;
  createSnapshot(workspaceId: string, keys?: string[]): Promise<SettingsSnapshot>;
}
