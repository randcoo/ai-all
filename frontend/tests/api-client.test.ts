import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentRunnerApiError, createAgentRunnerApi } from "../src/shared/api/client";

const workspaceId = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd0";
const jobId = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd9";
const findingId = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dda";
const finalFinding = {
  id: findingId,
  job_id: jobId,
  synthesis_run_id: null,
  source_type: "synthesis",
  confidence: 0.9,
  needs_human_review: true,
  evidence: [],
  sources: [],
  severity: "p1",
  issue_type: "correctness",
  title: "Handle expired tokens",
  path: "src/auth.py",
  line: 42,
  side: "right",
  body: "Expired tokens are accepted.",
  suggestion: "Reject expired tokens.",
  translations: {
    zh: { title: "处理过期令牌", body: "接受了过期令牌。", suggestion: "拒绝过期令牌。" },
    ko: { title: "만료 토큰 처리", body: "만료된 토큰이 허용됩니다.", suggestion: "만료 토큰을 거부하세요." },
  },
  status: "pending",
  reviewer_note: null,
  github_comment_id: null,
  github_comment_url: null,
  publish_error: null,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  etag: '"finding-v1"',
};

const canonicalJob = {
  id: jobId,
  workspace_id: workspaceId,
  repository: "example/repository",
  repository_id: "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd8",
  pr_number: 9,
  base_branch: "main",
  head_sha: "b".repeat(40),
  mode: "standard",
  source: "api",
  status: "completed",
  review_status: "awaiting_review",
  finding_count: 1,
  pending_count: 1,
  approved_count: 0,
  changes_requested_count: 0,
  published_count: 0,
  failed_count: 0,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });

describe("PostgreSQL Agent Runner API client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists only the configured Workspace's canonical Job metadata", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ jobs: [{
      id: jobId,
      workspace_id: workspaceId,
      repository: "example/repository",
      pr_number: 9,
      base_branch: "main",
      head_sha: "b".repeat(40),
      mode: "standard",
      source: "api",
      status: "completed",
      review_status: "awaiting_review",
      summary: "One issue",
      error: null,
      finding_count: 1,
      pending_count: 1,
      approved_count: 0,
      changes_requested_count: 0,
      published_count: 0,
      failed_count: 0,
      created_at: "2026-12-01T10:00:00Z",
      updated_at: "2026-12-01T10:00:00Z",
      queued_at: "2026-12-01T10:00:00Z",
      started_at: null,
      finished_at: null,
    }] }));
    vi.stubGlobal("fetch", fetchMock);

    const jobs = await createAgentRunnerApi("secret-key", workspaceId).listJobs();

    expect(jobs[0].request.repository).toBe("example/repository");
    expect(jobs[0].request.pr_number).toBe(9);
    expect(jobs[0]).not.toHaveProperty("request_snapshot");
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/agent-runner/v1/workspaces/${workspaceId}/review-jobs`,
      expect.objectContaining({ headers: expect.objectContaining({ "X-API-Key": "secret-key" }) }),
    );
  });

  it("loads Final Findings for the selected Job and normalizes canonical values", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(json(canonicalJob))
      .mockResolvedValueOnce(json([finalFinding]));
    vi.stubGlobal("fetch", fetchMock);

    const detail = await createAgentRunnerApi("secret-key", workspaceId).getJob(jobId);

    expect(detail.findings[0]).toMatchObject({ id: findingId, severity: "P1", side: "RIGHT", etag: '"finding-v1"' });
    expect(detail.request.repository).toBe("example/repository");
    expect(detail.approved_count).toBe(0);
    expect(detail.finding_count).toBe(1);
    expect(detail).not.toHaveProperty("request_snapshot");
    expect(detail).not.toHaveProperty("config_snapshot");
    expect(fetchMock).toHaveBeenNthCalledWith(1,
      `/api/agent-runner/v1/review-jobs/${jobId}`,
      expect.anything());
    expect(fetchMock).toHaveBeenNthCalledWith(2,
      `/api/agent-runner/v1/review-jobs/${jobId}/final-findings`,
      expect.anything());
  });

  it("sends the displayed ETag when editing and deciding", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(json({ ...finalFinding, title: "Updated", severity: "p1", side: "right", etag: '"finding-v2"' }))
      .mockResolvedValueOnce(json({ ...finalFinding, status: "approved", etag: '"finding-v3"' }));
    vi.stubGlobal("fetch", fetchMock);
    const api = createAgentRunnerApi("secret-key", workspaceId);

    await api.updateFinding(findingId, { title: "Updated" }, '"finding-v1"');
    await api.decideFinding(findingId, "approved", "Verified", '"finding-v2"');

    expect(fetchMock).toHaveBeenNthCalledWith(1,
      `/api/agent-runner/v1/final-findings/${findingId}`,
      expect.objectContaining({ method: "PATCH", headers: expect.objectContaining({ "If-Match": '"finding-v1"' }), body: JSON.stringify({ title: "Updated" }) }));
    expect(fetchMock).toHaveBeenNthCalledWith(2,
      `/api/agent-runner/v1/final-findings/${findingId}/decision`,
      expect.objectContaining({ method: "POST", headers: expect.objectContaining({ "If-Match": '"finding-v2"' }), body: JSON.stringify({ decision: "approved", reviewer_note: "Verified" }) }));
  });

  it("surfaces RFC 9457 status and code without losing the detail", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(json({
        type: "urn:nexa:problem:final_finding.etag_mismatch",
        title: "Conflict",
        status: 409,
        code: "final_finding.etag_mismatch",
        detail: "If-Match does not match the current Final Finding",
      }, 409))
      .mockResolvedValueOnce(json({
        type: "urn:nexa:problem:final_finding.etag_mismatch",
        title: "Conflict",
        status: 409,
        code: "final_finding.etag_mismatch",
        detail: "If-Match does not match the current Final Finding",
      }, 409)));

    const promise = createAgentRunnerApi("secret-key", workspaceId).getJob(jobId);
    const error = await promise.catch((cause: unknown) => cause);
    expect(error).toBeInstanceOf(AgentRunnerApiError);
    expect(error).toMatchObject({ status: 409, code: "final_finding.etag_mismatch", detail: "If-Match does not match the current Final Finding" });
  });

  it("approves and publishes through the canonical single-finding route", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ claimed: 1, published: 1, failed: 0, results: [] }));
    vi.stubGlobal("fetch", fetchMock);

    await createAgentRunnerApi("secret-key", workspaceId).publishFinding(findingId, "zh");

    expect(fetchMock).toHaveBeenCalledWith(
      `/api/agent-runner/v1/final-findings/${findingId}/approve-and-publish`,
      expect.objectContaining({ method: "POST", body: JSON.stringify({ language: "zh" }) }),
    );
  });

  it("normalizes PostgreSQL Worker status and refuses missing Workspace context", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ configured: 2, alive: 1, idle: 1, busy: 0, queued_jobs: 0, running_jobs: 0, workers: [{ id: "worker-1", pod_name: "reviewer-1", status: "online", current_task_id: null }] }));
    vi.stubGlobal("fetch", fetchMock);
    const api = createAgentRunnerApi("secret-key", workspaceId);

    expect((await api.getWorkerStatus()).workers[0]).toEqual({ name: "reviewer-1", status: "idle", job_id: null });
    await expect(createAgentRunnerApi("secret-key").listJobs()).rejects.toMatchObject({ code: "agent_runner.workspace_required" });
  });
});
