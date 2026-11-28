import { afterEach, describe, expect, it, vi } from "vitest";
import { createAgentRunnerApi } from "../src/shared/api/client";

describe("Agent Runner API client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends the API key and uses the modular endpoint", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ jobs: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const jobs = await createAgentRunnerApi("secret-key").listJobs();

    expect(jobs).toEqual([]);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/agent-runner/v1/admin/jobs",
      expect.objectContaining({
        headers: expect.objectContaining({ "X-API-Key": "secret-key" }),
      }),
    );
  });

  it("surfaces backend error details", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Invalid API key" }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    await expect(createAgentRunnerApi("wrong").listJobs()).rejects.toThrow(
      "Invalid API key",
    );
  });

  it("publishes one finding in the selected language", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ claimed: 1, published: 1, failed: 0 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await createAgentRunnerApi("secret-key").publishFinding("finding-1", "zh");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/agent-runner/v1/admin/findings/finding-1/publish",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ language: "zh" }),
      }),
    );
  });
});
