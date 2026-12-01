import type {
  AgentRunnerApi,
  Finding,
  FindingUpdate,
  JobStatus,
  PublishResult,
  RemediationRun,
  ReviewJob,
  ReviewJobDetail,
  ReviewLanguage,
  ReviewStatus,
  Severity,
  Side,
  WorkerPoolStatus,
  WorkerStatus,
} from "../../modules/agent-runner/types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const API_PREFIX = "/api/agent-runner/v1";

interface Problem {
  status?: number;
  code?: string;
  detail?: string;
  errors?: { field?: string; message?: string }[];
}

export class AgentRunnerApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly errors: { field?: string; message?: string }[];

  constructor(problem: Problem) {
    super(problem.detail || `Agent Runner request failed with HTTP ${problem.status ?? 0}`);
    this.name = "AgentRunnerApiError";
    this.status = problem.status ?? 0;
    this.code = problem.code || "agent_runner.unknown_error";
    this.detail = problem.detail || this.message;
    this.errors = problem.errors || [];
  }
}

interface CanonicalJob {
  id: string;
  workspace_id?: string;
  repository?: string;
  repository_id?: string;
  pr_number: number;
  base_branch: string;
  head_sha: string;
  mode: "standard" | "custom";
  source: "api" | "github_webhook" | "github_poll";
  status: JobStatus;
  review_status?: ReviewStatus;
  synthesis_status?: string;
  manual_synthesis?: boolean;
  summary?: string | null;
  error?: string | null;
  finding_count?: number;
  pending_count?: number;
  approved_count?: number;
  changes_requested_count?: number;
  published_count?: number;
  failed_count?: number;
  created_at: string;
  updated_at: string;
  queued_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
}

interface CanonicalFinding {
  id: string;
  job_id: string;
  severity: Severity | Lowercase<Severity>;
  issue_type: string;
  title: string;
  path: string;
  line: number;
  side: Side | Lowercase<Side>;
  body: string;
  suggestion: string;
  translations: Finding["translations"];
  status: Finding["status"];
  reviewer_note: string | null;
  github_comment_id: number | null;
  github_comment_url: string | null;
  publish_error: string | null;
  created_at: string;
  updated_at: string;
  etag: string;
  evidence: NonNullable<Finding["evidence"]>;
  sources: NonNullable<Finding["sources"]>;
  confidence: number | null;
  source_type: "synthesis" | "manual";
  synthesis_run_id: string | null;
}

interface CanonicalWorker {
  id: string;
  pod_name: string;
  status: "starting" | "online" | "busy" | "stopped" | "offline";
  current_task_id: string | null;
}

async function request<T>(apiKey: string, path: string, init: RequestInit = {}): Promise<T> {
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
    throw new AgentRunnerApiError({
      status: 0,
      code: "agent_runner.network_unavailable",
      detail: "Cannot reach the Nexa API. Check the backend and CORS settings.",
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
    const problem: Problem = typeof payload === "object" && payload !== null
      ? { ...(payload as Problem), status: response.status }
      : { status: response.status, detail: typeof payload === "string" ? payload : undefined };
    throw new AgentRunnerApiError(problem);
  }
  return payload as T;
}

function normalizeJob(job: CanonicalJob): ReviewJob {
  const findingCount = job.finding_count ?? 0;
  const pendingCount = job.pending_count ?? 0;
  const approvedCount = job.approved_count ?? 0;
  const publishedCount = job.published_count ?? 0;
  const failedCount = job.failed_count ?? 0;
  const changesRequestedCount = job.changes_requested_count ?? 0;
  return {
    id: job.id,
    status: job.status,
    request: {
      repository: job.repository ?? job.repository_id ?? "Unknown repository",
      pr_number: job.pr_number,
      base_branch: job.base_branch,
      head_sha: job.head_sha,
      mode: job.mode,
      custom_prompt: null,
      source: job.source,
      comment_enabled: false,
    },
    result: null,
    error: job.error ?? null,
    attempts: 0,
    created_at: job.created_at,
    updated_at: job.updated_at,
    started_at: job.started_at ?? null,
    finished_at: job.finished_at ?? null,
    comment_status: null,
    comment_error: null,
    comment_url: null,
    summary: job.summary ?? null,
    raw_output: null,
    review_status: job.review_status ?? (findingCount > 0 && findingCount === publishedCount ? "published" : "awaiting_review"),
    finding_count: findingCount,
    p0_count: 0,
    p1_count: 0,
    p2_count: 0,
    p3_count: 0,
    pending_count: pendingCount,
    approved_count: approvedCount,
    changes_requested_count: changesRequestedCount,
    published_count: publishedCount,
    failed_count: failedCount,
  };
}

function normalizeFinding(finding: CanonicalFinding): Finding {
  return {
    ...finding,
    severity: finding.severity.toUpperCase() as Severity,
    side: finding.side.toUpperCase() as Side,
  };
}

function normalizeUpdate(update: FindingUpdate): FindingUpdate {
  return {
    ...update,
    ...(update.severity ? { severity: update.severity.toLowerCase() as FindingUpdate["severity"] } : {}),
    ...(update.side ? { side: update.side.toLowerCase() as FindingUpdate["side"] } : {}),
  };
}

function requireEtag(etag: string | undefined): string {
  if (!etag) {
    throw new AgentRunnerApiError({
      status: 428,
      code: "final_finding.etag_required",
      detail: "Refresh the Final Finding before retrying this change.",
    });
  }
  return etag;
}

function normalizePublishResult(result: PublishResult & { results?: unknown[] }): PublishResult {
  return { claimed: result.claimed ?? 0, published: result.published ?? 0, failed: result.failed ?? 0, retried: result.retried };
}

export function createAgentRunnerApi(apiKey: string, workspaceId?: string): AgentRunnerApi {
  const workspacePath = () => {
    if (!workspaceId) {
      throw new AgentRunnerApiError({
        status: 503,
        code: "agent_runner.workspace_required",
        detail: "VITE_WORKSPACE_ID must identify an existing PostgreSQL Workspace.",
      });
    }
    return `/workspaces/${encodeURIComponent(workspaceId)}/review-jobs`;
  };

  return {
    listJobs: async () => {
      const payload = await request<{ jobs: CanonicalJob[] }>(apiKey, workspacePath());
      return payload.jobs.map(normalizeJob);
    },
    getJob: async (jobId) => {
      const [job, findings] = await Promise.all([
        request<CanonicalJob>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}`),
        request<CanonicalFinding[]>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}/final-findings`),
      ]);
      return { ...normalizeJob(job), findings: findings.map(normalizeFinding) };
    },
    getWorkerStatus: async () => {
      const payload = await request<Omit<WorkerPoolStatus, "workers"> & { workers: CanonicalWorker[] }>(apiKey, "/admin/workers");
      return {
        ...payload,
        workers: payload.workers.map((worker): WorkerStatus => ({
          name: worker.pod_name,
          status: worker.status === "online" ? "idle" : worker.status === "offline" ? "stopped" : worker.status,
          job_id: worker.current_task_id,
        })),
      };
    },
    updateFinding: (findingId, update, etag) =>
      request<CanonicalFinding>(apiKey, `/final-findings/${encodeURIComponent(findingId)}`, {
        method: "PATCH",
        headers: { "If-Match": requireEtag(etag) },
        body: JSON.stringify(normalizeUpdate(update)),
      }).then(normalizeFinding),
    decideFinding: (findingId, decision, reviewerNote, etag) =>
      request<CanonicalFinding>(apiKey, `/final-findings/${encodeURIComponent(findingId)}/decision`, {
        method: "POST",
        headers: { "If-Match": requireEtag(etag) },
        body: JSON.stringify({ decision, reviewer_note: reviewerNote }),
      }).then(normalizeFinding),
    publishFinding: (findingId, language = "en") =>
      request<PublishResult>(apiKey, `/final-findings/${encodeURIComponent(findingId)}/approve-and-publish`, {
        method: "POST",
        body: JSON.stringify({ language }),
      }).then(normalizePublishResult),
    publishJob: (jobId, language: ReviewLanguage = "en") =>
      request<PublishResult>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}/publish`, {
        method: "POST",
        body: JSON.stringify({ language }),
      }).then(normalizePublishResult),
    retryFailed: (jobId, language: ReviewLanguage = "en") =>
      request<PublishResult>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}/retry-failed`, {
        method: "POST",
        body: JSON.stringify({ language }),
      }).then(normalizePublishResult),
    requestChanges: (jobId, language: ReviewLanguage = "en") =>
      request<{
        id: number;
        html_url: string;
        event: "REQUEST_CHANGES" | "COMMENT";
        fallback: "self_authored_comment" | null;
        already_requested: boolean;
      }>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}/request-changes`, {
        method: "POST",
        body: JSON.stringify({ language }),
      }),
    startRemediation: (jobId, requiredChecks) =>
      request<RemediationRun>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}/remediation`, {
        method: "POST",
        body: JSON.stringify({ required_checks: requiredChecks }),
      }),
    getRemediation: (runId) =>
      request<RemediationRun>(apiKey, `/remediation-runs/${encodeURIComponent(runId)}`),
    listRemediation: (jobId) =>
      request<{ runs: RemediationRun[] }>(apiKey, `/review-jobs/${encodeURIComponent(jobId)}/remediation`)
        .then((payload) => payload.runs),
  };
}
