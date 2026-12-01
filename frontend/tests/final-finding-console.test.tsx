import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AgentRunnerPage } from "../src/modules/agent-runner/pages/AgentRunnerPage";
import { AgentRunnerApiError } from "../src/shared/api/client";
import type { AgentRunnerApi, Finding, ReviewJob, ReviewJobDetail, WorkerPoolStatus } from "../src/modules/agent-runner/types";

const job: ReviewJob = {
  id: "job-1",
  status: "completed",
  request: { repository: "example/repository", pr_number: 9, base_branch: "main", head_sha: "b".repeat(40), mode: "standard", custom_prompt: null, source: "api", comment_enabled: false },
  result: null,
  error: null,
  attempts: 0,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  started_at: null,
  finished_at: "2026-12-01T10:01:00Z",
  comment_status: null,
  comment_error: null,
  comment_url: null,
  summary: "One issue",
  raw_output: null,
  review_status: "awaiting_review",
  finding_count: 1,
  p0_count: 0,
  p1_count: 1,
  p2_count: 0,
  p3_count: 0,
  pending_count: 1,
  approved_count: 0,
  changes_requested_count: 0,
  published_count: 0,
  failed_count: 0,
};

const finding: Finding = {
  id: "finding-1",
  job_id: "job-1",
  etag: '"v1"',
  severity: "P1",
  issue_type: "correctness",
  title: "Reject expired tokens",
  path: "src/auth.py",
  line: 42,
  side: "RIGHT",
  body: "Expired tokens are accepted.",
  suggestion: "Check the expiry before refresh.",
  translations: {
    zh: { title: "拒绝过期令牌", body: "接受了过期令牌。", suggestion: "刷新前检查过期时间。" },
    ko: { title: "만료 토큰 거부", body: "만료 토큰이 허용됩니다.", suggestion: "갱신 전 만료 시간을 확인하세요." },
  },
  status: "pending",
  reviewer_note: null,
  github_comment_id: null,
  github_comment_url: null,
  publish_error: null,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
  evidence: [{ excerpt_id: "evidence-1", path: "src/auth.py", start_line: 40, end_line: 44, explanation: "The expiry check occurs after refresh." }],
  sources: [{ task_finding_id: "task-finding-1", decision: "accepted", cluster_id: null, cluster_fingerprint: null, rationale: "Confirmed by synthesis." }],
  confidence: 0.95,
  source_type: "synthesis",
  synthesis_run_id: "run-1",
};

const workers: WorkerPoolStatus = { configured: 2, alive: 1, idle: 1, busy: 0, queued_jobs: 0, running_jobs: 0, workers: [] };

function apiWith(overrides: Partial<AgentRunnerApi> = {}): AgentRunnerApi {
  const detail: ReviewJobDetail = { ...job, findings: [finding] };
  return {
    listJobs: vi.fn().mockResolvedValue([job]),
    getJob: vi.fn().mockResolvedValue(detail),
    getWorkerStatus: vi.fn().mockResolvedValue(workers),
    updateFinding: vi.fn().mockResolvedValue({ ...finding, title: "Updated", etag: '"v2"' }),
    decideFinding: vi.fn().mockResolvedValue({ ...finding, status: "approved", etag: '"v2"' }),
    publishFinding: vi.fn(),
    publishJob: vi.fn(),
    retryFailed: vi.fn(),
    requestChanges: vi.fn(),
    startRemediation: vi.fn(),
    getRemediation: vi.fn(),
    listRemediation: vi.fn().mockResolvedValue([]),
    ...overrides,
  };
}

describe("PostgreSQL Final Finding Console", () => {
  it("shows canonical evidence and lineage and hides Live job creation", async () => {
    const user = userEvent.setup();
    render(<AgentRunnerPage api={apiWith()} demo={false} />);

    expect(await screen.findByRole("heading", { name: "Reject expired tokens" })).toBeInTheDocument();
    expect(screen.getByText("The expiry check occurs after refresh.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /new review/i })).not.toBeInTheDocument();
    await user.click(screen.getByText("Source lineage (1)"));
    expect(screen.getByText("Confirmed by synthesis.")).toBeInTheDocument();
  });

  it("renders an actionable empty state without fabricating a Job", async () => {
    render(<AgentRunnerPage api={apiWith({ listJobs: vi.fn().mockResolvedValue([]), getJob: vi.fn() })} demo={false} />);

    expect(await screen.findByText("No matching reviews")).toBeInTheDocument();
    expect(screen.getByText(/Reviews appear here after the API/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Reject expired tokens" })).not.toBeInTheDocument();
  });

  it("shows a truthful outage and recovers through retry", async () => {
    const user = userEvent.setup();
    const listJobs = vi.fn()
      .mockRejectedValueOnce(new AgentRunnerApiError({ status: 503, code: "review_queue.storage_unavailable", detail: "Review queue storage is unavailable" }))
      .mockResolvedValueOnce([job]);
    render(<AgentRunnerPage api={apiWith({ listJobs })} demo={false} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("review_queue.storage_unavailable, HTTP 503");
    expect(screen.queryByRole("heading", { name: "Reject expired tokens" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /refresh/i }));
    expect(await screen.findByRole("heading", { name: "Reject expired tokens" })).toBeInTheDocument();
  });

  it("preserves the pinned draft on conflict until the latest version is explicitly loaded", async () => {
    const user = userEvent.setup();
    const updateFinding = vi.fn()
      .mockRejectedValueOnce(new AgentRunnerApiError({ status: 409, code: "final_finding.etag_mismatch", detail: "If-Match does not match the current Final Finding" }))
      .mockRejectedValueOnce(new AgentRunnerApiError({ status: 409, code: "final_finding.etag_mismatch", detail: "If-Match does not match the current Final Finding" }))
      .mockResolvedValueOnce({ ...finding, title: "Another reviewer's title", etag: '"v3"' });
    const detail: ReviewJobDetail = { ...job, findings: [finding] };
    const getJob = vi.fn()
      .mockResolvedValueOnce(detail)
      .mockResolvedValueOnce({ ...job, findings: [{ ...finding, title: "Another reviewer's title", etag: '"v2"' }] })
      .mockResolvedValueOnce({ ...job, findings: [{ ...finding, title: "Another reviewer's title", etag: '"v2"' }] });
    render(<AgentRunnerPage api={apiWith({ getJob, updateFinding })} demo={false} />);

    const title = await screen.findByRole("heading", { name: "Reject expired tokens" });
    const card = title.closest("article")!;
    await user.click(within(card).getByRole("button", { name: /^Edit$/ }));
    const dialog = screen.getByRole("dialog", { name: "Edit finding" });
    const titleInput = within(dialog).getByDisplayValue("Reject expired tokens");
    await user.clear(titleInput);
    await user.type(titleInput, "My corrected title");
    await user.click(within(dialog).getByRole("button", { name: /save finding/i }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Your draft is preserved");
    expect(within(dialog).getByDisplayValue("My corrected title")).toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { name: "Another reviewer's title" })).toBeInTheDocument();
    expect(updateFinding).toHaveBeenNthCalledWith(1, "finding-1", expect.objectContaining({ title: "My corrected title", severity: "P1", side: "RIGHT", translations: finding.translations }), '"v1"');
    await user.click(within(dialog).getByRole("button", { name: /save finding/i }));
    expect(updateFinding).toHaveBeenNthCalledWith(2, "finding-1", expect.objectContaining({ title: "My corrected title" }), '"v1"');
    await user.click(within(dialog).getByRole("button", { name: /load latest version/i }));
    expect(within(dialog).getByDisplayValue("Another reviewer's title")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /save finding/i }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(updateFinding).toHaveBeenNthCalledWith(3, "finding-1", expect.objectContaining({ title: "Another reviewer's title" }), '"v2"');
  });

  it("clears stale details when another Job cannot be loaded", async () => {
    const user = userEvent.setup();
    const otherJob = { ...job, id: "job-2", request: { ...job.request, repository: "other/repository", pr_number: 10 } };
    const getJob = vi.fn()
      .mockResolvedValueOnce({ ...job, findings: [finding] })
      .mockRejectedValueOnce(new AgentRunnerApiError({ status: 503, code: "review_queue.storage_unavailable", detail: "Review queue storage is unavailable" }));
    render(<AgentRunnerPage api={apiWith({ listJobs: vi.fn().mockResolvedValue([job, otherJob]), getJob })} demo={false} />);

    expect(await screen.findByRole("heading", { name: "Reject expired tokens" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /other\/repository/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("review_queue.storage_unavailable, HTTP 503");
    expect(screen.queryByRole("heading", { name: "Reject expired tokens" })).not.toBeInTheDocument();
    expect(screen.getByText("Select a review")).toBeInTheDocument();
  });

  it("keeps decision conflicts visible and retries with the refreshed ETag", async () => {
    const user = userEvent.setup();
    const decideFinding = vi.fn()
      .mockRejectedValueOnce(new AgentRunnerApiError({ status: 409, code: "final_finding.etag_mismatch", detail: "If-Match does not match the current Final Finding" }))
      .mockResolvedValueOnce({ ...finding, status: "approved", etag: '"v3"' });
    const latest = { ...job, findings: [{ ...finding, etag: '"v2"' }] };
    render(<AgentRunnerPage api={apiWith({ decideFinding, getJob: vi.fn().mockResolvedValue(latest) })} demo={false} />);

    const title = await screen.findByRole("heading", { name: "Reject expired tokens" });
    await user.click(within(title.closest("article")!).getByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Latest version loaded. Review it before retrying the decision.");
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(decideFinding).toHaveBeenNthCalledWith(2, "finding-1", "approved", undefined, '"v2"'));
  });

  it("shows approval translation errors without marking the Finding approved", async () => {
    const user = userEvent.setup();
    const decideFinding = vi.fn().mockRejectedValue(new AgentRunnerApiError({
      status: 422,
      code: "final_finding.translations_required",
      detail: "Complete zh and ko translations before approval.",
    }));
    render(<AgentRunnerPage api={apiWith({ decideFinding })} demo={false} />);
    const title = await screen.findByRole("heading", { name: "Reject expired tokens" });
    const card = title.closest("article")!;
    await user.click(within(card).getByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("final_finding.translations_required, HTTP 422");
    expect(within(card).getByText("Pending review")).toBeInTheDocument();
    expect(within(card).queryByText("Approved")).not.toBeInTheDocument();
    expect(decideFinding).toHaveBeenCalledWith("finding-1", "approved", undefined, '"v1"');
  });

  it("keeps published Findings read-only and explains their terminal state", async () => {
    render(<AgentRunnerPage api={apiWith({ getJob: vi.fn().mockResolvedValue({ ...job, findings: [{ ...finding, status: "published" }], pending_count: 0, published_count: 1, review_status: "published" }) })} demo={false} />);

    const title = await screen.findByRole("heading", { name: "Reject expired tokens" });
    const card = title.closest("article")!;
    expect(within(card).getByText(/Published inline comment. This Final Finding is read-only/)).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /^Edit$/ })).not.toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /^Approve$/ })).not.toBeInTheDocument();
  });

  it("edits required translations and forwards them to the canonical client", async () => {
    const user = userEvent.setup();
    const api = apiWith();
    render(<AgentRunnerPage api={api} demo={false} />);
    const title = await screen.findByRole("heading", { name: "Reject expired tokens" });
    await user.click(within(title.closest("article")!).getByRole("button", { name: /^Edit$/ }));
    const dialog = screen.getByRole("dialog", { name: "Edit finding" });
    const koreanTitle = within(dialog).getByDisplayValue("만료 토큰 거부");
    await user.clear(koreanTitle);
    await user.type(koreanTitle, "만료 토큰 차단");
    await user.click(within(dialog).getByRole("button", { name: /save finding/i }));

    await waitFor(() => expect(api.updateFinding).toHaveBeenCalledWith("finding-1", expect.objectContaining({
      translations: expect.objectContaining({ ko: expect.objectContaining({ title: "만료 토큰 차단" }) }),
    }), '"v1"'));
  });
});
