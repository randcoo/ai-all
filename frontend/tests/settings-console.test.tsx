import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SettingsApiError } from "../src/shared/api/settings";
import { SettingsPage } from "../src/modules/settings/SettingsPage";
import type { SettingsApi } from "../src/modules/settings/types";


function fakeApi(): SettingsApi {
  return {
    listDefinitions: vi.fn().mockResolvedValue({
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
      ],
      feature_flags: [
        {
          code: "agent_runner.review.enabled",
          namespace: "agent_runner",
          default: false,
          description: "Allow Review execution",
          schema_version: 1,
        },
      ],
    }),
    getSetting: vi.fn().mockResolvedValue({
      key: "agent_runner.review.default_language",
      effective_value: "en",
      source: "default",
      schema_version: 1,
      is_override: false,
      etag: '"language-v1"',
    }),
    updateSetting: vi.fn().mockResolvedValue({
      key: "agent_runner.review.default_language",
      effective_value: "ko",
      source: "workspace",
      schema_version: 1,
      is_override: true,
      etag: '"language-v2"',
    }),
    deleteSetting: vi.fn(),
    listFeatureFlags: vi.fn().mockResolvedValue([]),
    setFlag: vi.fn(),
    createSnapshot: vi.fn(),
  };
}


describe("Settings Console", () => {
  it("refreshes an inherited Workspace value after a Global change", async () => {
    const api = fakeApi();
    const base = {
      key: "agent_runner.review.default_language",
      namespace: "agent_runner",
      value_type: "enum" as const,
      default: "en",
      description: "Default language for new reviews",
      sensitivity: "public" as const,
      restart_required: false,
      read_only: false,
      schema_version: 1,
      allowed_values: ["en", "zh", "ko"],
    };
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [
        { ...base, scope: "global", inherits_global: false },
        { ...base, scope: "workspace", inherits_global: true },
      ],
      feature_flags: [],
    });
    let globalValue: { value: string; source: "default" | "global"; etag: string } = { value: "en", source: "default", etag: '"language-global-v1"' };
    vi.mocked(api.getSetting).mockImplementation(async (key, workspaceId) => ({
      key,
      effective_value: globalValue.value,
      source: globalValue.source,
      schema_version: 1,
      is_override: globalValue.source !== "default",
      etag: globalValue.etag,
    }));
    vi.mocked(api.updateSetting).mockImplementation(async () => {
      globalValue = { value: "zh", source: "global", etag: '"language-global-v2"' };
      return {
        key: "agent_runner.review.default_language",
        effective_value: "zh",
        source: "global",
        schema_version: 1,
        is_override: true,
        etag: '"language-global-v2"',
      };
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    const editButtons = await screen.findAllByRole("button", { name: "Edit Default review language" });
    await user.click(editButtons[0]);
    await user.selectOptions(screen.getByLabelText("Value"), "zh");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(screen.getAllByText("zh", { exact: true })).toHaveLength(2));
  });

  it("keeps Global and Workspace values and ETags separate for the same key", async () => {
    const api = fakeApi();
    const base = {
      key: "agent_runner.review.default_language",
      namespace: "agent_runner",
      value_type: "enum" as const,
      default: "en",
      description: "Default language for new reviews",
      sensitivity: "public" as const,
      restart_required: false,
      read_only: false,
      schema_version: 1,
      allowed_values: ["en", "zh", "ko"],
    };
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [
        { ...base, scope: "global", inherits_global: false },
        { ...base, scope: "workspace", inherits_global: true },
      ],
      feature_flags: [],
    });
    vi.mocked(api.getSetting).mockImplementation(async (key, workspaceId) => ({
      key,
      effective_value: workspaceId ? "ko" : "en",
      source: workspaceId ? "workspace" : "global",
      schema_version: 1,
      is_override: true,
      etag: workspaceId ? '"language-workspace-v1"' : '"language-global-v1"',
    }));
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    const headings = await screen.findAllByRole("heading", { name: "Default review language" });
    expect(within(headings[0].closest("section")!).getByText("en", { exact: true })).toBeInTheDocument();
    expect(within(headings[1].closest("section")!).getByText("ko", { exact: true })).toBeInTheDocument();
    expect(within(headings[1].closest("section")!).getByText("Global override", { exact: true })).toBeInTheDocument();

    const editButtons = screen.getAllByRole("button", { name: "Edit Default review language" });
    await user.click(editButtons[1]);
    await user.selectOptions(screen.getByLabelText("Value"), "zh");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(api.updateSetting).toHaveBeenCalledWith(
      "workspace",
      "workspace-1",
      "agent_runner.review.default_language",
      "zh",
      '"language-workspace-v1"',
    ));
  });

  it("traps focus in the editor and returns it to the trigger on close", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    const trigger = await screen.findByRole("button", { name: "Edit Default review language" });
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Edit Default review language" });
    const value = within(dialog).getByLabelText("Value");
    await waitFor(() => expect(value).toHaveFocus());

    await user.tab({ shift: true });
    expect(within(dialog).getByRole("button", { name: "Close dialog" })).toHaveFocus();
    await user.tab({ shift: true });
    expect(within(dialog).getByRole("button", { name: "Save changes" })).toHaveFocus();

    await user.click(within(dialog).getByRole("button", { name: "Close dialog" }));
    expect(trigger).toHaveFocus();
  });

  it("renders full-width cards and saves a typed Workspace override", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    expect(await screen.findByRole("heading", { name: "Default review language" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Settings modules" })).toBeInTheDocument();
    expect(screen.getAllByText("Default", { exact: true }).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Edit Default review language" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit Default review language" });
    expect(dialog).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Value"), "ko");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => {
      expect(api.updateSetting).toHaveBeenCalledWith(
        "workspace",
        "workspace-1",
        "agent_runner.review.default_language",
        "ko",
        '"language-v1"',
      );
    });
    expect(screen.getByText("Override", { exact: true })).toBeInTheDocument();
    expect(screen.getByTitle('"language-v2"')).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Setting saved.");
  });

  it("shows an unavailable state and retries after PostgreSQL Runtime returns 503", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockRejectedValueOnce(new SettingsApiError({
      status: 503,
      code: "settings.unavailable",
      detail: "PostgreSQL Runtime storage is unavailable",
    }));
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    expect(await screen.findByRole("alert")).toHaveTextContent("PostgreSQL Runtime storage is unavailable");
    expect(screen.queryByRole("heading", { name: "Default review language" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "Default review language" })).toBeInTheDocument();
  });

  it("validates typed integer input before submitting a numeric value", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [
        {
          key: "agent_runner.task.max_attempts",
          namespace: "agent_runner",
          scope: "global",
          value_type: "integer",
          default: 2,
          description: "Maximum Provider attempts",
          sensitivity: "public",
          restart_required: false,
          read_only: false,
          schema_version: 1,
          allowed_values: [],
          inherits_global: false,
        },
      ],
      feature_flags: [],
    });
    vi.mocked(api.getSetting).mockResolvedValue({
      key: "agent_runner.task.max_attempts",
      effective_value: 2,
      source: "default",
      schema_version: 1,
      is_override: false,
      etag: '"attempts-v1"',
    });
    vi.mocked(api.updateSetting).mockResolvedValue({
      key: "agent_runner.task.max_attempts",
      effective_value: 3,
      source: "global",
      schema_version: 1,
      is_override: true,
      etag: '"attempts-v2"',
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Edit Max attempts" }));
    const value = screen.getByLabelText("Value");
    await user.clear(value);
    await user.type(value, "2.5");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Enter a whole number.")).toBeInTheDocument();
    expect(api.updateSetting).not.toHaveBeenCalled();

    await user.clear(value);
    await user.type(value, "3");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.updateSetting).toHaveBeenCalledWith(
      "global",
      null,
      "agent_runner.task.max_attempts",
      3,
      '"attempts-v1"',
    ));
  });

  it("previews the current configuration snapshot and explains Job immutability", async () => {
    const api = fakeApi();
    vi.mocked(api.createSnapshot).mockResolvedValue({
      workspace_id: "workspace-1",
      settings: [
        {
          key: "agent_runner.review.default_language",
          effective_value: "ko",
          source: "workspace",
          schema_version: 1,
          is_override: true,
          etag: '"language-v2"',
        },
      ],
      feature_flags: [
        {
          code: "agent_runner.review.enabled",
          effective_value: true,
          source: "workspace",
          schema_version: 1,
          is_override: true,
          etag: '"flag-v2"',
        },
      ],
      created_at: "2026-11-30T10:00:00Z",
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Preview snapshot" }));
    const dialog = await screen.findByRole("dialog", { name: "Configuration snapshot" });

    expect(api.createSnapshot).toHaveBeenCalledWith("workspace-1", [
      "agent_runner.review.default_language",
      "agent_runner.worker.reviewer_replicas",
    ]);
    expect(await within(dialog).findByText("ko")).toBeInTheDocument();
    expect(within(dialog).getAllByText("workspace", { exact: true })).toHaveLength(2);
    expect(within(dialog).getAllByText("v1", { exact: true })).toHaveLength(2);
    expect(within(dialog).getByText("agent_runner.review.enabled")).toBeInTheDocument();
    expect(within(dialog).getByText(/Existing Review Jobs keep their immutable snapshots/)).toBeInTheDocument();
  });

  it("confirms override deletion and displays the inherited value", async () => {
    const api = fakeApi();
    vi.mocked(api.getSetting).mockImplementation(async (key) => key === "agent_runner.review.default_language"
      ? {
          key,
          effective_value: "ko",
          source: "workspace",
          schema_version: 1,
          is_override: true,
          etag: '"language-workspace-v2"',
        }
      : {
          key,
          effective_value: 2,
          source: "global",
          schema_version: 1,
          is_override: true,
          etag: '"replicas-v1"',
        });
    vi.mocked(api.deleteSetting).mockResolvedValue({
      key: "agent_runner.review.default_language",
      effective_value: "en",
      source: "default",
      schema_version: 1,
      is_override: false,
      etag: '"language-v3"',
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Edit Default review language" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit Default review language" });
    await user.click(within(dialog).getByRole("button", { name: "Delete workspace override" }));
    expect(api.deleteSetting).not.toHaveBeenCalled();
    expect(within(dialog).getByText("Delete this Workspace override?")).toBeInTheDocument();
    expect(within(dialog).getByRole("alert")).toHaveFocus();
    await user.click(within(dialog).getByRole("button", { name: "Delete override" }));

    await waitFor(() => expect(api.deleteSetting).toHaveBeenCalledWith(
      "workspace",
      "workspace-1",
      "agent_runner.review.default_language",
      '"language-workspace-v2"',
    ));
    expect(await screen.findByLabelText("Effective source: default")).toBeInTheDocument();
    expect(screen.queryByText("null")).not.toBeInTheDocument();
  });

  it("does not replace a Workspace Feature Flag override with a Global change", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [],
      feature_flags: [
        {
          code: "agent_runner.review.enabled",
          namespace: "agent_runner",
          default: false,
          description: "Allow Review execution",
          schema_version: 1,
        },
      ],
    });
    vi.mocked(api.listFeatureFlags).mockImplementation(async (workspaceId) => [
      {
        code: "agent_runner.review.enabled",
        effective_value: false,
        source: workspaceId ? "workspace" : "default",
        schema_version: 1,
        is_override: Boolean(workspaceId),
        etag: workspaceId ? '"flag-workspace-v1"' : '"flag-global-v1"',
      },
    ]);
    vi.mocked(api.setFlag).mockResolvedValue({
      code: "agent_runner.review.enabled",
      effective_value: true,
      source: "global",
      schema_version: 1,
      is_override: true,
      etag: '"flag-global-v2"',
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Enable Review execution" }));
    const dialog = await screen.findByRole("dialog", { name: "Enable Review execution" });
    await user.selectOptions(within(dialog).getByLabelText("Scope"), "global");
    await user.type(within(dialog).getByLabelText("Reason"), "Enable globally");
    await user.click(within(dialog).getByLabelText("Confirm Review execution change for global"));
    await user.click(within(dialog).getByRole("button", { name: "Enable Review execution" }));

    await waitFor(() => expect(api.setFlag).toHaveBeenCalledWith(
      "agent_runner.review.enabled",
      { scope: "global", workspace_id: null, enabled: true, reason: "Enable globally" },
      '"flag-global-v1"',
    ));
    expect(await screen.findByRole("button", { name: "Enable Review execution" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Disable Review execution" })).not.toBeInTheDocument();
  });

  it("preserves a Feature Flag draft and reapplies it after an ETag conflict", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [],
      feature_flags: [
        {
          code: "agent_runner.review.enabled",
          namespace: "agent_runner",
          default: false,
          description: "Allow Review execution",
          schema_version: 1,
        },
      ],
    });
    vi.mocked(api.listFeatureFlags)
      .mockResolvedValueOnce([
        {
          code: "agent_runner.review.enabled",
          effective_value: false,
          source: "default",
          schema_version: 1,
          is_override: false,
          etag: '"flag-v1"',
        },
      ])
      .mockResolvedValueOnce([
        {
          code: "agent_runner.review.enabled",
          effective_value: false,
          source: "default",
          schema_version: 1,
          is_override: false,
          etag: '"flag-v2"',
        },
      ]);
    vi.mocked(api.setFlag)
      .mockRejectedValueOnce(new SettingsApiError({
        status: 409,
        code: "settings.version_conflict",
        detail: "Another user changed this Feature Flag.",
      }))
      .mockResolvedValueOnce({
        code: "agent_runner.review.enabled",
        effective_value: true,
        source: "global",
        schema_version: 1,
        is_override: true,
        etag: '"flag-v3"',
      });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Enable Review execution" }));
    const dialog = await screen.findByRole("dialog", { name: "Enable Review execution" });
    await user.type(within(dialog).getByLabelText("Reason"), "Enable the review pilot");
    await user.click(within(dialog).getByLabelText("Confirm Review execution change for global"));
    await user.click(within(dialog).getByRole("button", { name: "Enable Review execution" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Another user changed this Feature Flag.");
    expect(within(dialog).getByLabelText("Reason")).toHaveValue("Enable the review pilot");
    await user.click(within(dialog).getByRole("button", { name: "Keep my draft" }));
    await waitFor(() => expect(within(dialog).queryByRole("alert")).not.toBeInTheDocument());
    await user.click(within(dialog).getByRole("button", { name: "Enable Review execution" }));

    await waitFor(() => expect(api.setFlag).toHaveBeenLastCalledWith(
      "agent_runner.review.enabled",
      {
        scope: "global",
        workspace_id: null,
        enabled: true,
        reason: "Enable the review pilot",
      },
      '"flag-v2"',
    ));
  });

  it("freezes Feature Flag scope while a mutation is in flight", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [],
      feature_flags: [
        {
          code: "agent_runner.review.enabled",
          namespace: "agent_runner",
          default: false,
          description: "Allow Review execution",
          schema_version: 1,
        },
      ],
    });
    vi.mocked(api.listFeatureFlags).mockResolvedValue([
      {
        code: "agent_runner.review.enabled",
        effective_value: false,
        source: "default",
        schema_version: 1,
        is_override: false,
        etag: '"flag-v1"',
      },
    ]);
    let resolveMutation!: (value: Awaited<ReturnType<SettingsApi["setFlag"]>>) => void;
    vi.mocked(api.setFlag).mockImplementation(() => new Promise((resolve) => { resolveMutation = resolve; }));
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Enable Review execution" }));
    const dialog = await screen.findByRole("dialog", { name: "Enable Review execution" });
    await user.type(within(dialog).getByLabelText("Reason"), "Enable globally");
    await user.click(within(dialog).getByLabelText("Confirm Review execution change for global"));
    await user.click(within(dialog).getByRole("button", { name: "Enable Review execution" }));

    await waitFor(() => expect(api.setFlag).toHaveBeenCalledTimes(1));
    expect(within(dialog).getByLabelText("Scope")).toBeDisabled();
    resolveMutation({
      code: "agent_runner.review.enabled",
      effective_value: true,
      source: "global",
      schema_version: 1,
      is_override: true,
      etag: '"flag-v2"',
    });
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
  });

  it("requires a reason and confirmation before changing a Feature Flag", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [],
      feature_flags: [
        {
          code: "agent_runner.review.enabled",
          namespace: "agent_runner",
          default: false,
          description: "Allow Review execution",
          schema_version: 1,
        },
      ],
    });
    vi.mocked(api.listFeatureFlags).mockResolvedValue([
      {
        code: "agent_runner.review.enabled",
        effective_value: false,
        source: "default",
        schema_version: 1,
        is_override: false,
        etag: '"flag-v1"',
      },
    ]);
    vi.mocked(api.setFlag).mockResolvedValue({
      code: "agent_runner.review.enabled",
      effective_value: true,
      source: "workspace",
      schema_version: 1,
      is_override: true,
      etag: '"flag-v2"',
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Enable Review execution" }));
    const dialog = await screen.findByRole("dialog", { name: "Enable Review execution" });
    await user.selectOptions(within(dialog).getByLabelText("Scope"), "workspace");
    await user.click(within(dialog).getByRole("button", { name: "Enable Review execution" }));

    expect(within(dialog).getByRole("alert")).toHaveTextContent("A reason is required.");
    expect(api.setFlag).not.toHaveBeenCalled();

    await user.type(within(dialog).getByLabelText("Reason"), "Enable the review pilot");
    await user.click(within(dialog).getByLabelText("Confirm Review execution change for workspace"));
    await user.click(within(dialog).getByRole("button", { name: "Enable Review execution" }));

    await waitFor(() => expect(api.setFlag).toHaveBeenCalledWith(
      "agent_runner.review.enabled",
      {
        scope: "workspace",
        workspace_id: "workspace-1",
        enabled: true,
        reason: "Enable the review pilot",
      },
      '"flag-v1"',
    ));
    expect(await screen.findByRole("button", { name: "Disable Review execution" })).toBeInTheDocument();
  });

  it("does not render Secret-shaped values returned by the API", async () => {
    const api = fakeApi();
    const setting = {
      key: "integrations.github.connection",
      namespace: "integrations",
      scope: "global" as const,
      value_type: "object" as const,
      default: {},
      description: "GitHub connection metadata",
      sensitivity: "public" as const,
      restart_required: false,
      read_only: false,
      schema_version: 1,
      allowed_values: [],
      inherits_global: false,
    };
    const secretValue = { password: "should-never-render" };
    vi.mocked(api.listDefinitions).mockResolvedValue({ settings: [setting], feature_flags: [] });
    vi.mocked(api.getSetting).mockResolvedValue({
      key: setting.key,
      effective_value: secretValue,
      source: "global",
      schema_version: 1,
      is_override: true,
      etag: '"connection-v1"',
    });
    vi.mocked(api.createSnapshot).mockResolvedValue({
      workspace_id: "workspace-1",
      settings: [{
        key: setting.key,
        effective_value: secretValue,
        source: "global",
        schema_version: 1,
        is_override: true,
        etag: '"connection-v1"',
      }],
      feature_flags: [],
      created_at: "2026-11-30T10:00:00Z",
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Integrations" }));
    expect(await screen.findByText("Managed outside Settings")).toBeInTheDocument();
    expect(screen.queryByText("should-never-render")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit Connection" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview snapshot" }));
    const dialog = await screen.findByRole("dialog", { name: "Configuration snapshot" });
    expect(within(dialog).queryByText("should-never-render")).not.toBeInTheDocument();
  });

  it("rejects pasted Secret material before calling the Settings API", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [
        {
          key: "integrations.github.enterprise_host",
          namespace: "integrations",
          scope: "global",
          value_type: "string",
          default: "github.example.com",
          description: "Enterprise host",
          sensitivity: "public",
          restart_required: false,
          read_only: false,
          schema_version: 1,
          allowed_values: [],
          inherits_global: false,
        },
      ],
      feature_flags: [],
    });
    vi.mocked(api.getSetting).mockResolvedValue({
      key: "integrations.github.enterprise_host",
      effective_value: "github.example.com",
      source: "default",
      schema_version: 1,
      is_override: false,
      etag: '"host-v1"',
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Integrations" }));
    await user.click(await screen.findByRole("button", { name: "Edit Enterprise host" }));
    await user.clear(screen.getByLabelText("Value"));
    await user.type(screen.getByLabelText("Value"), "-----BEGIN ENCRYPTED PRIVATE KEY-----");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Secret material cannot be saved in generic Settings.",
    );
    expect(api.updateSetting).not.toHaveBeenCalled();
  });

  it("routes Secret-reference Settings to the dedicated credential flow", async () => {
    const api = fakeApi();
    vi.mocked(api.listDefinitions).mockResolvedValue({
      settings: [
        {
          key: "integrations.github.credential_ref",
          namespace: "integrations",
          scope: "global",
          value_type: "resource_reference",
          default: null,
          description: "GitHub App credential",
          sensitivity: "secret-reference",
          restart_required: false,
          read_only: false,
          schema_version: 1,
          allowed_values: [],
          inherits_global: false,
        },
      ],
      feature_flags: [],
    });
    vi.mocked(api.getSetting).mockResolvedValue({
      key: "integrations.github.credential_ref",
      effective_value: "ghp_shouldNeverRender",
      source: "global",
      schema_version: 1,
      is_override: true,
      etag: '"credential-v1"',
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Integrations" }));

    expect(await screen.findByRole("heading", { name: "Credential ref" })).toBeInTheDocument();
    expect(screen.queryByText("ghp_shouldNeverRender")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit Credential ref" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Provider Credentials" })).toHaveAttribute(
      "href",
      "/docs#/provider-credentials",
    );
  });

  it("does not copy a Secret-shaped refreshed value into the editor", async () => {
    const api = fakeApi();
    const secret = "-----BEGIN ENCRYPTED PRIVATE KEY-----";
    let languageReads = 0;
    vi.mocked(api.getSetting).mockImplementation(async (key) => {
      if (key !== "agent_runner.review.default_language") {
        return {
          key,
          effective_value: 2,
          source: "global",
          schema_version: 1,
          is_override: true,
          etag: '"replicas-v1"',
        };
      }
      languageReads += 1;
      return {
        key,
        effective_value: languageReads === 1 ? "en" : secret,
        source: languageReads === 1 ? "default" : "global",
        schema_version: 1,
        is_override: languageReads > 1,
        etag: languageReads === 1 ? '"language-v1"' : '"language-v2"',
      };
    });
    vi.mocked(api.updateSetting).mockRejectedValue(new SettingsApiError({
      status: 409,
      code: "settings.version_conflict",
      detail: "Another user changed this Setting.",
    }));
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Edit Default review language" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit Default review language" });
    await user.selectOptions(within(dialog).getByLabelText("Value"), "ko");
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await user.click(await within(dialog).findByRole("button", { name: "Refresh value" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("The latest value contains Secret material");
    expect(within(dialog).getByLabelText("Value")).not.toHaveValue(secret);
    expect(within(dialog).queryByText(secret)).not.toBeInTheDocument();
  });

  it("keeps the draft and offers refresh after an ETag conflict", async () => {
    const api = fakeApi();
    vi.mocked(api.updateSetting).mockRejectedValue(new SettingsApiError({
      status: 409,
      code: "settings.version_conflict",
      detail: "Another user changed this Setting.",
    }));
    let languageReads = 0;
    vi.mocked(api.getSetting).mockImplementation(async (key) => {
      if (key === "agent_runner.worker.reviewer_replicas") {
        return {
          key,
          effective_value: 2,
          source: "global",
          schema_version: 1,
          is_override: true,
          etag: '"replicas-v1"',
        };
      }
      languageReads += 1;
      return {
        key,
        effective_value: languageReads === 1 ? "en" : "zh",
        source: languageReads === 1 ? "default" : "global",
        schema_version: 1,
        is_override: languageReads > 1,
        etag: languageReads === 1 ? '"language-v1"' : '"language-v2"',
      };
    });
    const user = userEvent.setup();
    render(<SettingsPage api={api} workspaceId="workspace-1" />);

    await user.click(await screen.findByRole("button", { name: "Edit Default review language" }));
    await user.selectOptions(screen.getByLabelText("Value"), "ko");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Another user changed this Setting.");
    expect(screen.getByLabelText("Value")).toHaveValue("ko");
    await user.click(screen.getByRole("button", { name: "Refresh value" }));
    await waitFor(() => expect(screen.getByLabelText("Value")).toHaveValue("zh"));
    expect(
      vi.mocked(api.getSetting).mock.calls.filter(
        ([key]) => key === "agent_runner.review.default_language",
      ),
    ).toHaveLength(2);
  });
});
