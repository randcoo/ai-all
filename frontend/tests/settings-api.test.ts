import { afterEach, describe, expect, it, vi } from "vitest";
import { createSettingsApi, SettingsApiError } from "../src/shared/api/settings";


describe("Settings API client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("loads definitions and effective values with workspace context", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ settings: [], feature_flags: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ key: "agent_runner.review.default_language", effective_value: "zh", source: "workspace", schema_version: 1, is_override: true, etag: '"v1"' }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const api = createSettingsApi("secret-key");
    await api.listDefinitions();
    const value = await api.getSetting("agent_runner.review.default_language", "workspace-1");

    expect(value.effective_value).toBe("zh");
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/settings/v1/definitions",
      expect.objectContaining({ headers: expect.objectContaining({ "X-API-Key": "secret-key" }) }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/settings/v1/effective?key=agent_runner.review.default_language&workspace_id=workspace-1",
      expect.any(Object),
    );
  });

  it("sends If-Match for scoped Setting and Feature Flag mutations", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ key: "agent_runner.review.default_language", etag: '"v2"' }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ code: "agent_runner.review.enabled", etag: '"v2"' }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    const api = createSettingsApi("secret-key");
    await api.updateSetting("workspace", "workspace-1", "agent_runner.review.default_language", "ko", '"v1"');
    await api.setFlag("agent_runner.review.enabled", {
      scope: "workspace",
      workspace_id: "workspace-1",
      enabled: true,
      reason: "Enable review for acceptance",
    }, '"v1"');

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/settings/v1/workspaces/workspace-1/agent_runner.review.default_language",
      expect.objectContaining({
        method: "PATCH",
        headers: expect.objectContaining({ "If-Match": '"v1"' }),
        body: JSON.stringify({ value: "ko" }),
      }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/settings/v1/feature-flags/agent_runner.review.enabled",
      expect.objectContaining({
        method: "PATCH",
        headers: expect.objectContaining({ "If-Match": '"v1"' }),
        body: JSON.stringify({ scope: "workspace", workspace_id: "workspace-1", enabled: true, reason: "Enable review for acceptance" }),
      }),
    );
  });

  it("requests a snapshot for all supplied Setting keys", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      workspace_id: "workspace-1",
      settings: [],
      feature_flags: [],
      created_at: "2026-11-30T10:00:00Z",
    }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await createSettingsApi("secret-key").createSnapshot("workspace-1", [
      "platform.ui.menu.agent_runner.visible",
      "agent_runner.review.default_language",
    ]);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/settings/v1/snapshots",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          workspace_id: "workspace-1",
          keys: [
            "platform.ui.menu.agent_runner.visible",
            "agent_runner.review.default_language",
          ],
        }),
      }),
    );
  });

  it("uses the HTTP status when a problem body omits it", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Invalid API key" }), {
        status: 401,
        headers: { "Content-Type": "application/problem+json" },
      }),
    ));

    const error = await createSettingsApi("wrong").listDefinitions().catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(SettingsApiError);
    expect(error).toMatchObject({ status: 401, detail: "Invalid API key" });
  });

  it("preserves RFC 9457 status, code, and field errors", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({
        type: "urn:nexa:problem:settings.version_conflict",
        title: "Settings version conflict",
        status: 409,
        code: "settings.version_conflict",
        detail: "If-Match does not match",
        errors: [{ field: "value", message: "Refresh and reapply" }],
      }), { status: 409, headers: { "Content-Type": "application/problem+json" } }),
    ));

    const error = await createSettingsApi("secret-key")
      .updateSetting("global", null, "agent_runner.review.default_language", "fr", '"stale"')
      .catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(SettingsApiError);
    expect(error).toMatchObject({
      status: 409,
      code: "settings.version_conflict",
      detail: "If-Match does not match",
      errors: [{ field: "value", message: "Refresh and reapply" }],
    });
  });
});
