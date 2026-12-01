import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AgentRunnerPage } from "../src/modules/agent-runner/pages/AgentRunnerPage";
import type {
  AgentRunnerApi,
  Finding,
  RemediationRun,
  ReviewJob,
  ReviewJobDetail,
  WorkerPoolStatus,
} from "../src/modules/agent-runner/types";

const job: ReviewJob = {
  id: "job-1",
  status: "completed",
  request: {
    repository: "example/repository",
    pr_number: 9,
    base_branch: "main",
    head_sha: "b".repeat(40),
    mode: "standard",
    custom_prompt: null,
    source: "github_poll",
    comment_enabled: false,
  },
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
  title: "Reject expired tokens",
  path: "src/auth.py",
  line: 40,
  side: "RIGHT",
  body: "Expiry is checked after refresh.",
  suggestion: "Check expiry first.",
  translations: null,
  status: "pending",
  reviewer_note: null,
  github_comment_id: null,
  github_comment_url: null,
  publish_error: null,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

const workers: WorkerPoolStatus = {
  configured: 2,
  alive: 1,
  idle: 1,
  busy: 0,
  queued_jobs: 0,
  running_jobs: 0,
  workers: [],
};

const run: RemediationRun = {
  id: "run-1",
  workspace_id: "workspace-1",
  job_id: "job-1",
  actor_user_id: "user-1",
  max_rounds: 2,
  round_count: 1,
  status: "awaiting_checks",
  findings_snapshot: [],
  base_branch: "main",
  source_head_sha: "b".repeat(40),
  head_sha: "a".repeat(40),
  branch_name: "nexa/remediation/run-1",
  pr_number: 42,
  pr_url: "https://github.com/example/repository/pull/42",
  required_checks: ["ci"],
  worker_name: null,
  lease_expires_at: null,
  error: null,
  merged_at: null,
  created_at: "2026-12-01T10:02:00Z",
  updated_at: "2026-12-01T10:02:00Z",
};

function apiWith(overrides: Partial<AgentRunnerApi> = {}): AgentRunnerApi {
  const detail: ReviewJobDetail = { ...job, findings: [finding] };
  return {
    listJobs: vi.fn().mockResolvedValue([job]),
    getJob: vi.fn().mockResolvedValue(detail),
    getWorkerStatus: vi.fn().mockResolvedValue(workers),
    updateFinding: vi.fn(),
    decideFinding: vi.fn(),
    publishFinding: vi.fn(),
    publishJob: vi.fn(),
    retryFailed: vi.fn(),
    requestChanges: vi.fn(),
    startRemediation: vi.fn().mockResolvedValue(run),
    getRemediation: vi.fn().mockResolvedValue(run),
    listRemediation: vi.fn().mockResolvedValue([]),
    ...overrides,
  };
}

describe("Findings remediation panel", () => {
  it("starts a remediation run with the entered required checks", async () => {
    const user = userEvent.setup();
    const api = apiWith();
    render(<AgentRunnerPage api={api} demo={false} />);

    await user.click(
      await screen.findByRole("button", { name: /start remediation/i }),
    );

    expect(api.startRemediation).toHaveBeenCalledWith("job-1", ["ci"]);
    expect(
      await screen.findByText("Remediation run queued. Nexa will open a fix PR and wait for required checks."),
    ).toBeInTheDocument();
  });

  it("renders a canonical remediation run with its PR link and checks", async () => {
    const api = apiWith({ listRemediation: vi.fn().mockResolvedValue([run]) });
    render(<AgentRunnerPage api={api} demo={false} />);

    expect(await screen.findByText("Round 1 of 2")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open remediation PR/i })).toHaveAttribute(
      "href",
      "https://github.com/example/repository/pull/42",
    );
    expect(screen.getByText("Required checks: ci")).toBeInTheDocument();
  });

  it("does not offer remediation when no run exists but validation state is missing", async () => {
    const user = userEvent.setup();
    const api = apiWith();
    render(<AgentRunnerPage api={api} demo={false} />);

    const input = await screen.findByLabelText("Required check names");
    await user.clear(input);
    await user.click(screen.getByRole("button", { name: /start remediation/i }));

    expect(api.startRemediation).not.toHaveBeenCalled();
    expect(
      await screen.findByRole("alert"),
    ).toHaveTextContent(/at least one required check/i);
  });
});
