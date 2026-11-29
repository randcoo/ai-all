import { useEffect, useMemo, useRef, useState } from "react";
import { Icon } from "../../shared/components/Icon";
import { Modal } from "../../shared/components/Modal";
import { SettingsApiError } from "../../shared/api/settings";
import type {
  EffectiveFeatureFlag,
  EffectiveSetting,
  FeatureFlagDefinition,
  SettingDefinition,
  SettingScope,
  SettingsApi,
  SettingsSnapshot,
} from "./types";


interface SettingsPageProps {
  api: SettingsApi;
  workspaceId: string;
  demo?: boolean;
  onConfigurationChange?: () => void;
}


const moduleLabels: { key: string; label: string; icon: "bot" | "grid" | "message" | "graph" }[] = [
  { key: "agent_runner", label: "Agent Runner", icon: "bot" },
  { key: "platform", label: "Platform", icon: "grid" },
  { key: "integrations", label: "Integrations", icon: "message" },
  { key: "works_bot", label: "Works Bot", icon: "grid" },
  { key: "message_platform", label: "Message Platform", icon: "message" },
  { key: "graphify", label: "Graphify", icon: "graph" },
];


const settingLabels: Record<string, string> = {
  "agent_runner.review.default_language": "Default review language",
  "agent_runner.worker.reviewer_replicas": "Reviewer replicas",
  "agent_runner.worker.heartbeat_interval_seconds": "Heartbeat interval",
  "agent_runner.worker.lease_ttl_seconds": "Lease duration",
  "agent_runner.task.auto_retry_max": "Automatic retry limit",
  "agent_runner.poll.enabled": "Repository polling",
  "agent_runner.poll.interval_seconds": "Polling interval",
  "platform.ui.menu.agent_runner.visible": "Agent Runner menu",
  "platform.feature.agent_runner.enabled": "Agent Runner feature",
  "platform.audit.retention_days": "Audit retention",
  "integrations.gh_cli.enabled": "GitHub CLI integration",
  "integrations.gh_cli.auto_update": "Automatic CLI updates",
};


const flagLabels: Record<string, string> = {
  "agent_runner.review.enabled": "Review execution",
  "platform.feature.agent_runner.enabled": "Agent Runner",
};


function settingStateKey(scope: SettingScope, key: string) {
  return `${scope}:${key}`;
}


function titleForFlag(code: string) {
  const label = flagLabels[code] || code.split(".").at(-1)?.replaceAll("_", " ") || code;
  return label.charAt(0).toUpperCase() + label.slice(1);
}


function titleFor(definition: SettingDefinition) {
  const label = settingLabels[definition.key] || definition.key.split(".").at(-1)?.replaceAll("_", " ") || definition.key;
  return label.charAt(0).toUpperCase() + label.slice(1);
}


function isSecretKey(key: string) {
  return /(?:^|[._-])(token|password|passwd|secret|credential|ciphertext|private[_-]?key|api[_-]?key|access[_-]?key)(?:$|[._-])/i.test(key);
}


function isSecretDefinition(definition: SettingDefinition) {
  return definition.sensitivity === "secret-reference" || isSecretKey(definition.key);
}


function containsSecret(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(containsSecret);
  if (typeof value === "object" && value !== null) {
    return Object.entries(value).some(([key, item]) => isSecretKey(key) || containsSecret(item));
  }
  if (typeof value !== "string") return false;
  return /-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----/.test(value)
    || /\b(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{16,}\b/.test(value)
    || /["']?(?:token|password|passwd|secret|api[_-]?key|access[_-]?key|access[_-]?token|private[_-]?key|ciphertext)["']?\s*[:=]\s*["']?[^"'\s,}]+/i.test(value);
}


function settingsErrorMessage(caught: unknown, fallback: string) {
  return caught instanceof SettingsApiError
    ? `${caught.detail} (HTTP ${caught.status}, ${caught.code})`
    : fallback;
}


function parseSettingValue(definition: SettingDefinition, draft: unknown): { value?: unknown; error?: string } {
  if (definition.value_type === "boolean" || definition.value_type === "enum") return { value: draft };
  if (definition.value_type === "integer" || definition.value_type === "duration") {
    const value = typeof draft === "number" ? draft : Number(String(draft).trim());
    if (String(draft).trim() === "" || !Number.isSafeInteger(value)) return { error: "Enter a whole number." };
    if (definition.value_type === "duration" && value < 0) return { error: "Enter a non-negative number of seconds." };
    return { value };
  }
  if (definition.value_type === "object" || definition.value_type === "resource_reference") {
    let value: unknown;
    try {
      value = typeof draft === "string" ? JSON.parse(draft) : draft;
    } catch {
      return { error: "Enter a valid JSON object." };
    }
    if (typeof value !== "object" || value === null || Array.isArray(value)) return { error: "Enter a JSON object." };
    if (definition.value_type === "resource_reference") {
      const reference = value as Record<string, unknown>;
      if (typeof reference.resource_type !== "string" || !reference.resource_type.trim()
        || typeof reference.id !== "string"
        || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(reference.id)) {
        return { error: "Enter resource_type and a valid resource UUID." };
      }
    }
    return { value };
  }
  return { value: String(draft) };
}


function draftText(value: unknown) {
  return typeof value === "object" && value !== null ? JSON.stringify(value) : String(value ?? "");
}


function formatValue(value: unknown) {
  if (typeof value === "boolean") return value ? "Enabled" : "Disabled";
  if (value === null || value === undefined || value === "") return "Not set";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}


export function SettingsPage({ api, workspaceId, demo = false, onConfigurationChange }: SettingsPageProps) {
  const [definitions, setDefinitions] = useState<SettingDefinition[]>([]);
  const [flagDefinitions, setFlagDefinitions] = useState<FeatureFlagDefinition[]>([]);
  const [flags, setFlags] = useState<EffectiveFeatureFlag[]>([]);
  const [effective, setEffective] = useState<Record<string, EffectiveSetting>>({});
  const [module, setModule] = useState("agent_runner");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [editing, setEditing] = useState<SettingDefinition | null>(null);
  const [draft, setDraft] = useState<unknown>("");
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState<SettingsApiError | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [flagEditor, setFlagEditor] = useState<EffectiveFeatureFlag | null>(null);
  const [flagScope, setFlagScope] = useState<SettingScope>("global");
  const [flagEnabled, setFlagEnabled] = useState(false);
  const [flagReason, setFlagReason] = useState("");
  const [flagConfirmed, setFlagConfirmed] = useState(false);
  const [flagSaving, setFlagSaving] = useState(false);
  const [flagRefreshing, setFlagRefreshing] = useState(false);
  const [flagError, setFlagError] = useState<string | null>(null);
  const [flagFieldError, setFlagFieldError] = useState<string | null>(null);
  const [flagConflict, setFlagConflict] = useState<SettingsApiError | null>(null);
  const [snapshotOpen, setSnapshotOpen] = useState(false);
  const [snapshot, setSnapshot] = useState<SettingsSnapshot | null>(null);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);
  const deleteButtonRef = useRef<HTMLButtonElement>(null);
  const deleteConfirmationRef = useRef<HTMLDivElement>(null);
  const wasConfirmingDelete = useRef(false);

  useEffect(() => {
    if (confirmingDelete) {
      wasConfirmingDelete.current = true;
      deleteConfirmationRef.current?.focus();
    } else if (wasConfirmingDelete.current) {
      wasConfirmingDelete.current = false;
      deleteButtonRef.current?.focus();
    }
  }, [confirmingDelete]);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const catalog = await api.listDefinitions();
      const values = await Promise.all(
        catalog.settings.map((definition) =>
          api.getSetting(
            definition.key,
            definition.scope === "workspace" ? workspaceId : null,
          ),
        ),
      );
      const effectiveFlags = await api.listFeatureFlags(workspaceId);
      setDefinitions(catalog.settings);
      setFlagDefinitions(catalog.feature_flags);
      setEffective(Object.fromEntries(catalog.settings.map((definition, index) => [
        settingStateKey(definition.scope, definition.key),
        values[index],
      ])));
      setFlags(effectiveFlags);
    } catch (caught) {
      setError(settingsErrorMessage(caught, "Settings could not be loaded."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [api, workspaceId]);

  const visible = useMemo(
    () => definitions.filter((definition) => definition.namespace === module),
    [definitions, module],
  );
  const visibleFlags = useMemo(
    () => flags.filter((flag) => flagDefinitions.some((definition) => definition.code === flag.code && definition.namespace === module)),
    [flags, flagDefinitions, module],
  );

  function openEditor(definition: SettingDefinition) {
    setEditing(definition);
    setDraft(effective[settingStateKey(definition.scope, definition.key)]?.effective_value ?? definition.default ?? "");
    setError(null);
    setConflict(null);
    setFormError(null);
    setFieldError(null);
    setConfirmingDelete(false);
  }

  async function refreshValue(preserveDraft: boolean) {
    if (!editing) return;
    setSaving(true);
    setError(null);
    setFormError(null);
    try {
      const latest = await api.getSetting(
        editing.key,
        editing.scope === "workspace" ? workspaceId : null,
      );
      setEffective((current) => ({
        ...current,
        [settingStateKey(editing.scope, editing.key)]: latest,
      }));
      if (containsSecret(latest.effective_value)) {
        if (!preserveDraft) setDraft("");
        setFieldError("Secret values cannot be edited in generic Settings.");
        setFormError("The latest value contains Secret material and was not copied into the editor.");
        setConflict(null);
        return;
      }
      if (!preserveDraft) setDraft(latest.effective_value);
      setConflict(null);
    } catch (caught) {
      setFormError(settingsErrorMessage(caught, "Setting could not be refreshed."));
    } finally {
      setSaving(false);
    }
  }

  async function save() {
    if (!editing) return;
    setError(null);
    setConflict(null);
    setFormError(null);
    setFieldError(null);
    if (containsSecret(draft)) {
      setFormError("Secret material cannot be saved in generic Settings. Use the dedicated credential flow.");
      return;
    }
    const parsed = parseSettingValue(editing, draft);
    if (parsed.error) {
      setFieldError(parsed.error);
      return;
    }
    setSaving(true);
    try {
      const value = await api.updateSetting(
        editing.scope,
        editing.scope === "workspace" ? workspaceId : null,
        editing.key,
        parsed.value,
        effective[settingStateKey(editing.scope, editing.key)].etag,
      );
      setEffective((current) => ({
        ...current,
        [settingStateKey(editing.scope, editing.key)]: value,
      }));
      setEditing(null);
      setStatus("Setting saved.");
      onConfigurationChange?.();
      if (editing.scope === "global" && definitions.some((definition) => definition.scope === "workspace" && definition.key === editing.key)) {
        void load();
      }
    } catch (caught) {
      if (caught instanceof SettingsApiError && [409, 428].includes(caught.status)) {
        setConflict(caught);
      } else {
        setFormError(settingsErrorMessage(caught, "Setting could not be saved."));
        if (caught instanceof SettingsApiError) {
          const valueError = caught.errors.find((item) => item.field === "value" || item.field?.startsWith("value."));
          if (valueError?.message) setFieldError(valueError.message);
        }
      }
    } finally {
      setSaving(false);
    }
  }

  async function deleteOverride() {
    if (!editing) return;
    setSaving(true);
    setFormError(null);
    setConflict(null);
    try {
      const value = await api.deleteSetting(
        editing.scope,
        editing.scope === "workspace" ? workspaceId : null,
        editing.key,
        effective[settingStateKey(editing.scope, editing.key)].etag,
      );
      setEffective((current) => ({
        ...current,
        [settingStateKey(editing.scope, editing.key)]: value,
      }));
      setEditing(null);
      setConfirmingDelete(false);
      setStatus("Setting override deleted.");
      onConfigurationChange?.();
      if (editing.scope === "global" && definitions.some((definition) => definition.scope === "workspace" && definition.key === editing.key)) {
        void load();
      }
    } catch (caught) {
      setConfirmingDelete(false);
      if (caught instanceof SettingsApiError && [409, 428].includes(caught.status)) {
        setConflict(caught);
      } else {
        setFormError(settingsErrorMessage(caught, "Setting override could not be deleted."));
      }
    } finally {
      setSaving(false);
    }
  }

  function openFlagEditor(flag: EffectiveFeatureFlag) {
    setFlagEditor(flag);
    setFlagScope(flag.source === "workspace" ? "workspace" : "global");
    setFlagEnabled(!flag.effective_value);
    setFlagReason("");
    setFlagConfirmed(false);
    setFlagError(null);
    setFlagFieldError(null);
    setFlagConflict(null);
  }

  async function refreshFlag(preserveDraft: boolean, scope: SettingScope = flagScope) {
    if (!flagEditor) return;
    setFlagRefreshing(true);
    setFlagError(null);
    setFlagFieldError(null);
    try {
      const latestFlags = await api.listFeatureFlags(scope === "workspace" ? workspaceId : null);
      const latest = latestFlags.find((flag) => flag.code === flagEditor.code);
      if (!latest) throw new SettingsApiError({ status: 404, detail: "Feature Flag not found" });
      setFlagEditor(latest);
      if (scope === "workspace") {
        setFlags((current) => current.map((flag) => flag.code === latest.code ? latest : flag));
      }
      if (!preserveDraft) {
        setFlagEnabled(!latest.effective_value);
        setFlagConfirmed(false);
      }
      setFlagConflict(null);
    } catch (caught) {
      setFlagError(settingsErrorMessage(caught, "Feature Flag could not be refreshed."));
    } finally {
      setFlagRefreshing(false);
    }
  }

  async function changeFlagScope(scope: SettingScope) {
    if (scope === flagScope || flagSaving || flagRefreshing) return;
    setFlagScope(scope);
    setFlagConfirmed(false);
    setFlagConflict(null);
    await refreshFlag(true, scope);
  }

  async function saveFlag() {
    if (!flagEditor) return;
    setFlagError(null);
    setFlagFieldError(null);
    setFlagConflict(null);
    if (!flagReason.trim()) {
      setFlagError("A reason is required.");
      return;
    }
    if (!flagConfirmed) {
      setFlagError("Confirm the Feature Flag change before continuing.");
      return;
    }
    setFlagSaving(true);
    try {
      const updated = await api.setFlag(
        flagEditor.code,
        {
          scope: flagScope,
          workspace_id: flagScope === "workspace" ? workspaceId : null,
          enabled: flagEnabled,
          reason: flagReason.trim(),
        },
        flagEditor.etag,
      );
      setFlags((current) => current.map((flag) => flag.code === updated.code
        ? flagScope === "workspace" || flag.source !== "workspace" ? updated : flag
        : flag));
      setFlagEditor(null);
      setStatus("Feature Flag updated.");
      onConfigurationChange?.();
    } catch (caught) {
      if (caught instanceof SettingsApiError && [409, 428].includes(caught.status)) {
        setFlagConflict(caught);
      } else {
        setFlagError(settingsErrorMessage(caught, "Feature Flag could not be saved."));
        if (caught instanceof SettingsApiError) {
          const reasonError = caught.errors.find((item) => item.field === "reason");
          if (reasonError?.message) setFlagFieldError(reasonError.message);
        }
      }
    } finally {
      setFlagSaving(false);
    }
  }

  async function previewSnapshot() {
    setSnapshotOpen(true);
    setSnapshot(null);
    setSnapshotError(null);
    setSnapshotLoading(true);
    try {
      setSnapshot(await api.createSnapshot(
        workspaceId,
        Array.from(new Set(definitions.map((definition) => definition.key))),
      ));
    } catch (caught) {
      setSnapshotError(settingsErrorMessage(caught, "Configuration snapshot could not be loaded."));
    } finally {
      setSnapshotLoading(false);
    }
  }

  return (
    <div className="settings-page">
      <a className="skip-link" href="#settings-main">Skip to Settings</a>
      <header className="page-header settings-header">
        <div>
          <span className="eyebrow">Platform configuration</span>
          <h1>Settings</h1>
          <p>Control modules, Workspaces, and review behavior from one place.</p>
        </div>
        <div className="settings-header-actions">
          <label className="field compact-field">
            <span>Workspace</span>
            <select value={workspaceId} disabled aria-label="Active workspace" title="Configured by VITE_WORKSPACE_ID">
              <option value={workspaceId}>{workspaceId}</option>
            </select>
          </label>
          <button className="button button-secondary" onClick={() => void load()}>{error ? "Retry" : "Refresh"}</button>
          <button className="button button-primary" onClick={() => void previewSnapshot()}>Preview snapshot</button>
        </div>
      </header>

      {demo && <div className="demo-banner">Interactive demo: Setting changes stay in this browser session and are not persisted.</div>}
      {status && <div className="page-notice" role="status">{status}</div>}

      <div className="settings-layout">
        <nav className="settings-rail" aria-label="Settings modules">
          {moduleLabels.map((item) => (
            <button
              key={item.key}
              className={`settings-rail-item ${module === item.key ? "active" : ""}`}
              onClick={() => setModule(item.key)}
              aria-current={module === item.key ? "page" : undefined}
              disabled={["works_bot", "message_platform", "graphify"].includes(item.key)}
            >
              <Icon name={item.icon} size={17} />
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <main id="settings-main" className="settings-main" tabIndex={-1}>
          {loading && <div className="page-notice" role="status">Loading Settings…</div>}
          {error && <div className="page-error" role="alert">{error}</div>}
          {!loading && !error && visible.length === 0 && (
            <div className="page-notice">No Settings are registered for this module yet.</div>
          )}
          {!error && (
            <div className="settings-stack">
            {visible.map((definition) => {
              const value = effective[settingStateKey(definition.scope, definition.key)];
              const secretSafe = isSecretDefinition(definition) || containsSecret(value?.effective_value);
              const globalOverride = definition.scope === "workspace"
                && definition.inherits_global
                && effective[settingStateKey("global", definition.key)]?.is_override;
              return (
                <section className="settings-card" key={settingStateKey(definition.scope, definition.key)} aria-labelledby={`setting-${definition.scope}-${definition.key}`}>
                  <header className="settings-card-header">
                    <div className="settings-card-title">
                      <span className="settings-card-icon"><Icon name="grid" size={17} /></span>
                      <div>
                        <h2 id={`setting-${definition.scope}-${definition.key}`}>{titleFor(definition)}</h2>
                        <p>{definition.description || definition.key}</p>
                      </div>
                    </div>
                    <div className="settings-card-actions">
                      <span className="badge badge-neutral">{definition.scope}</span>
                      {!secretSafe && !definition.read_only && (
                        <button
                          className="icon-button"
                          aria-label={`Edit ${titleFor(definition)}`}
                          title={`Edit ${titleFor(definition)}`}
                          onClick={() => openEditor(definition)}
                        >
                          <Icon name="edit" size={16} />
                        </button>
                      )}
                    </div>
                  </header>
                  {secretSafe ? (
                    <div className="settings-row">
                      <div>
                        <strong>Managed outside Settings</strong>
                        <span className="settings-key">Secret values are never rendered or saved here.</span>
                      </div>
                      <a className="text-link" href="/docs#/provider-credentials" target="_blank" rel="noreferrer">
                        Open Provider Credentials <Icon name="external" size={13} />
                      </a>
                    </div>
                  ) : (
                    <div className="settings-row">
                      <div>
                        <strong>{formatValue(value?.effective_value)}</strong>
                        <span className="settings-key">{definition.key}</span>
                        <div className="settings-meta">
                          {value?.is_override && <span className="badge badge-purple">Override</span>}
                          {globalOverride && <span className="badge badge-neutral">Global override</span>}
                          {value?.etag && <code className="etag-fingerprint" title={value.etag}>{value.etag.replace(/^"|"$/g, "").slice(0, 8)}</code>}
                        </div>
                      </div>
                      <div className="scope-spine" aria-label={`Effective source: ${value?.source ?? "default"}`}>
                        <span className={value?.source === "default" ? "active" : ""}>Default</span>
                        <Icon name="chevron" size={12} />
                        <span className={value?.source === "global" ? "active" : ""}>Global</span>
                        <Icon name="chevron" size={12} />
                        <span className={value?.source === "workspace" ? "active" : ""}>Workspace</span>
                      </div>
                      <span className="badge badge-purple">v{value?.schema_version ?? definition.schema_version}</span>
                    </div>
                  )}
                </section>
              );
            })}
            </div>
          )}
          {!error && visibleFlags.length > 0 && (
            <section className="settings-card">
              <header className="settings-card-header">
                <div className="settings-card-title">
                  <span className="settings-card-icon"><Icon name="grid" size={17} /></span>
                  <div><h2>Feature Flags</h2><p>Enable optional capabilities with an audited reason.</p></div>
                </div>
              </header>
              {visibleFlags.map((flag) => {
                const title = titleForFlag(flag.code);
                const definition = flagDefinitions.find((item) => item.code === flag.code);
                return (
                  <div className="settings-row" key={flag.code}>
                    <div>
                      <strong>{title}</strong>
                      <span className="settings-key">{definition?.description || flag.code}</span>
                      <div className="settings-meta">
                        <span className="badge badge-neutral">{flag.source}</span>
                        <span className="badge badge-neutral">v{flag.schema_version}</span>
                        {flag.is_override && <span className="badge badge-purple">Override</span>}
                        <code className="etag-fingerprint" title={flag.etag}>{flag.etag.replace(/^"|"$/g, "").slice(0, 8)}</code>
                      </div>
                    </div>
                    <span className="badge badge-neutral">{flag.effective_value ? "Enabled" : "Disabled"}</span>
                    <button
                      className={`button ${flag.effective_value ? "button-secondary" : "button-primary"}`}
                      onClick={() => openFlagEditor(flag)}
                      aria-label={`${flag.effective_value ? "Disable" : "Enable"} ${title}`}
                    >
                      {flag.effective_value ? "Disable" : "Enable"} {title}
                    </button>
                  </div>
                );
              })}
            </section>
          )}
        </main>
      </div>

      {editing && (
        <Modal
          title={`Edit ${titleFor(editing)}`}
          description={editing.description}
          onClose={() => setEditing(null)}
        >
          <form className="modal-body settings-form" onSubmit={(event) => { event.preventDefault(); if (!confirmingDelete) void save(); }}>
            {confirmingDelete ? (
              <div ref={deleteConfirmationRef} className="settings-delete-confirmation" role="alert" tabIndex={-1}>
                <span className="settings-card-icon"><Icon name="alert" size={18} /></span>
                <div>
                  <strong>Delete this {editing.scope === "workspace" ? "Workspace" : "Global"} override?</strong>
                  <p>The effective value will return to the next inherited source. Existing Review Job snapshots will not change.</p>
                </div>
              </div>
            ) : (
              <label className="field">
                <span>Value</span>
                {editing.value_type === "enum" ? (
                  <select
                    aria-label="Value"
                    value={String(draft)}
                    aria-invalid={Boolean(fieldError)}
                    aria-describedby={fieldError ? "setting-value-error" : undefined}
                    onChange={(event) => {
                      setDraft(editing.allowed_values.find((value) => String(value) === event.target.value));
                      setFieldError(null);
                    }}
                  >
                    {editing.allowed_values.map((value) => <option key={String(value)} value={String(value)}>{String(value)}</option>)}
                  </select>
                ) : editing.value_type === "boolean" ? (
                  <select
                    aria-label="Value"
                    value={String(draft)}
                    aria-invalid={Boolean(fieldError)}
                    aria-describedby={fieldError ? "setting-value-error" : undefined}
                    onChange={(event) => {
                      setDraft(event.target.value === "true");
                      setFieldError(null);
                    }}
                  >
                    <option value="true">Enabled</option><option value="false">Disabled</option>
                  </select>
                ) : (
                  <input
                    aria-label="Value"
                    type={["integer", "duration"].includes(editing.value_type) ? "number" : "text"}
                    step={["integer", "duration"].includes(editing.value_type) ? "1" : undefined}
                    value={draftText(draft)}
                    aria-invalid={Boolean(fieldError)}
                    aria-describedby={fieldError ? "setting-value-error" : undefined}
                    onChange={(event) => {
                      setDraft(event.target.value);
                      setFieldError(null);
                    }}
                  />
                )}
                {fieldError && <span id="setting-value-error" className="field-error">{fieldError}</span>}
              </label>
            )}
            {formError && <div className="form-error" role="alert">{formError}</div>}
            {conflict && (
              <div className="settings-conflict" role="alert">
                <div><Icon name="alert" size={18} /><strong>This Setting changed.</strong></div>
                <p>{conflict.detail} Refresh the value, or keep your draft and retry against the latest version.</p>
                <div className="settings-conflict-actions">
                  <button type="button" className="button button-secondary" disabled={saving} onClick={() => void refreshValue(false)}>Refresh value</button>
                  <button type="button" className="button button-primary" disabled={saving} onClick={() => void refreshValue(true)}>Keep my draft</button>
                </div>
              </div>
            )}
            <div className="modal-footer">
              {confirmingDelete ? (
                <>
                  <button type="button" className="button button-secondary" onClick={() => setConfirmingDelete(false)}>Keep override</button>
                  <button type="button" className="button button-danger" disabled={saving} onClick={() => void deleteOverride()}>
                    {saving ? "Deleting…" : "Delete override"}
                  </button>
                </>
              ) : (
                <>
                  {effective[settingStateKey(editing.scope, editing.key)]?.is_override && effective[settingStateKey(editing.scope, editing.key)]?.source === editing.scope && (
                    <button ref={deleteButtonRef} type="button" className="button button-text-danger settings-delete-action" onClick={() => setConfirmingDelete(true)}>
                      Delete {editing.scope} override
                    </button>
                  )}
                  <button type="button" className="button button-secondary" onClick={() => setEditing(null)}>Cancel</button>
                  <button type="submit" className="button button-primary" disabled={saving}>{saving ? "Saving…" : "Save changes"}</button>
                </>
              )}
            </div>
          </form>
        </Modal>
      )}

      {flagEditor && (
        <Modal
          title={`${flagEnabled ? "Enable" : "Disable"} ${titleForFlag(flagEditor.code)}`}
          description="Feature Flag changes are audited. Choose a scope and record why this change is needed."
          onClose={() => setFlagEditor(null)}
        >
          <form className="modal-body settings-form" onSubmit={(event) => { event.preventDefault(); void saveFlag(); }}>
            <label className="field">
              <span>Scope</span>
              <select value={flagScope} disabled={flagSaving || flagRefreshing} onChange={(event) => void changeFlagScope(event.target.value as SettingScope)}>
                <option value="global">Global</option>
                <option value="workspace">Workspace</option>
              </select>
            </label>
            <label className="field">
              <span>Reason</span>
              <textarea
                value={flagReason}
                onChange={(event) => { setFlagReason(event.target.value); setFlagFieldError(null); }}
                rows={3}
                aria-required="true"
                aria-invalid={Boolean(flagFieldError)}
                aria-describedby={flagFieldError ? "flag-reason-error" : undefined}
              />
              {flagFieldError && <span id="flag-reason-error" className="field-error">{flagFieldError}</span>}
            </label>
            <label className="field checkbox-field">
              <input type="checkbox" checked={flagConfirmed} onChange={(event) => setFlagConfirmed(event.target.checked)} />
              <span>Confirm {titleForFlag(flagEditor.code)} change for {flagScope}</span>
            </label>
            {flagError && <div className="form-error" role="alert">{flagError}</div>}
            {flagConflict && (
              <div className="settings-conflict" role="alert">
                <div><Icon name="alert" size={18} /><strong>This Feature Flag changed.</strong></div>
                <p>{flagConflict.detail} Refresh the state, or keep your intended change and retry with the latest ETag.</p>
                <div className="settings-conflict-actions">
                  <button type="button" className="button button-secondary" disabled={flagRefreshing} onClick={() => void refreshFlag(false)}>Refresh flag state</button>
                  <button type="button" className="button button-primary" disabled={flagRefreshing} onClick={() => void refreshFlag(true)}>Keep my draft</button>
                </div>
              </div>
            )}
            <div className="modal-footer">
              <button type="button" className="button button-secondary" onClick={() => setFlagEditor(null)}>Cancel</button>
              <button type="submit" className="button button-primary" disabled={flagSaving || flagRefreshing}>
                {flagRefreshing ? "Refreshing…" : flagSaving ? "Saving…" : `${flagEnabled ? "Enable" : "Disable"} ${titleForFlag(flagEditor.code)}`}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {snapshotOpen && (
        <Modal
          title="Configuration snapshot"
          description="A point-in-time preview of effective configuration for this Workspace."
          onClose={() => setSnapshotOpen(false)}
          wide
        >
          <div className="modal-body snapshot-body">
            <div className="page-notice">Existing Review Jobs keep their immutable snapshots. New Jobs use the configuration effective when they are created.</div>
            {snapshotLoading && <div className="page-notice" role="status">Loading snapshot…</div>}
            {snapshotError && (
              <div className="page-error" role="alert">
                <span>{snapshotError}</span>
                <button className="button button-secondary" onClick={() => void previewSnapshot()}>Retry</button>
              </div>
            )}
            {snapshot && (
              <>
                <p className="snapshot-created">Created <time dateTime={snapshot.created_at}>{new Date(snapshot.created_at).toLocaleString()}</time></p>
                <h3>Settings</h3>
                <div className="snapshot-table-wrap">
                  <table className="snapshot-table">
                    <thead><tr><th>Setting</th><th>Effective value</th><th>Source</th><th>Schema</th></tr></thead>
                    <tbody>
                      {snapshot.settings.filter((setting) => {
                        const definition = definitions.find((item) => item.key === setting.key);
                        return !isSecretKey(setting.key) && !containsSecret(setting.effective_value) && !(definition && isSecretDefinition(definition));
                      }).map((setting) => (
                        <tr key={setting.key}>
                          <td><code>{setting.key}</code>{setting.is_override && <span className="badge badge-purple">Override</span>}</td>
                          <td>{formatValue(setting.effective_value)}</td>
                          <td>{setting.source}</td>
                          <td>v{setting.schema_version}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <h3>Feature Flags</h3>
                <div className="snapshot-table-wrap">
                  <table className="snapshot-table">
                    <thead><tr><th>Feature Flag</th><th>State</th><th>Source</th><th>Schema</th></tr></thead>
                    <tbody>
                      {snapshot.feature_flags.map((flag) => (
                        <tr key={flag.code}>
                          <td><code>{flag.code}</code></td>
                          <td>{flag.effective_value ? "Enabled" : "Disabled"}</td>
                          <td>{flag.source}</td>
                          <td>v{flag.schema_version}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            <div className="modal-footer">
              <button className="button button-secondary" onClick={() => setSnapshotOpen(false)}>Close</button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
