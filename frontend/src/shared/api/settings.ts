import type {
  EffectiveFeatureFlag,
  EffectiveSetting,
  FeatureFlagMutation,
  SettingsApi,
  SettingsDefinitions,
  SettingsSnapshot,
  SettingScope,
} from "../../modules/settings/types";


const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const API_PREFIX = "/api/settings/v1";


interface SettingsProblem {
  type?: string;
  title?: string;
  status?: number;
  code?: string;
  detail?: string;
  errors?: { field?: string; message?: string }[];
}


export class SettingsApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly errors: { field?: string; message?: string }[];

  constructor(problem: SettingsProblem) {
    super(problem.detail || `Settings request failed with HTTP ${problem.status ?? 0}`);
    this.name = "SettingsApiError";
    this.status = problem.status ?? 0;
    this.code = problem.code || "settings.unknown_error";
    this.detail = problem.detail || this.message;
    this.errors = problem.errors || [];
  }
}


async function request<T>(
  apiKey: string,
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${API_PREFIX}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": apiKey,
        ...init.headers,
      },
    });
  } catch {
    throw new SettingsApiError({
      status: 0,
      code: "settings.network_unavailable",
      detail: "Cannot reach the Nexa API. Check the backend, Settings service, and CORS settings.",
    });
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }
  if (!response.ok) {
    const problem: SettingsProblem = typeof payload === "object" && payload !== null
      ? { ...(payload as SettingsProblem), status: response.status }
      : { status: response.status, detail: typeof payload === "string" ? payload : undefined };
    throw new SettingsApiError(problem);
  }
  return payload as T;
}


function settingPath(scope: SettingScope, workspaceId: string | null, key: string) {
  return scope === "global"
    ? `/global/${encodeURIComponent(key)}`
    : `/workspaces/${encodeURIComponent(workspaceId || "")}/${encodeURIComponent(key)}`;
}


export function createSettingsApi(apiKey: string): SettingsApi {
  return {
    listDefinitions: () => request<SettingsDefinitions>(apiKey, "/definitions"),
    getSetting: (key, workspaceId = null) => {
      const query = new URLSearchParams({ key });
      if (workspaceId) query.set("workspace_id", workspaceId);
      return request<EffectiveSetting>(apiKey, `/effective?${query.toString()}`);
    },
    updateSetting: (scope, workspaceId, key, value, etag) =>
      request<EffectiveSetting>(
        apiKey,
        settingPath(scope, workspaceId, key),
        {
          method: "PATCH",
          headers: { "If-Match": etag },
          body: JSON.stringify({ value }),
        },
      ),
    deleteSetting: (scope, workspaceId, key, etag) =>
      request<EffectiveSetting>(
        apiKey,
        settingPath(scope, workspaceId, key),
        {
          method: "DELETE",
          headers: { "If-Match": etag },
        },
      ),
    listFeatureFlags: async (workspaceId = null) => {
      const query = workspaceId ? `?${new URLSearchParams({ workspace_id: workspaceId })}` : "";
      const payload = await request<{ feature_flags: EffectiveFeatureFlag[] }>(
        apiKey,
        `/feature-flags${query}`,
      );
      return payload.feature_flags;
    },
    setFlag: (code, mutation: FeatureFlagMutation, etag) =>
      request<EffectiveFeatureFlag>(
        apiKey,
        `/feature-flags/${encodeURIComponent(code)}`,
        {
          method: "PATCH",
          headers: { "If-Match": etag },
          body: JSON.stringify(mutation),
        },
      ),
    createSnapshot: (workspaceId, keys) =>
      request<SettingsSnapshot>(apiKey, "/snapshots", {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspaceId, ...(keys ? { keys } : {}) }),
      }),
  };
}
