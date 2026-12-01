import type {
  AgentRunnerApi,
  CreateReviewInput,
  Finding,
  FindingStatus,
  RemediationRun,
  ReviewJob,
  ReviewJobDetail,
  ReviewStatus,
} from "./types";

const NOW = "2026-11-27T14:30:00.000Z";

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function job(
  value: Partial<ReviewJobDetail> & Pick<ReviewJobDetail, "id" | "request">,
): ReviewJobDetail {
  return {
    status: "completed",
    result: null,
    error: null,
    attempts: 1,
    created_at: NOW,
    updated_at: NOW,
    started_at: NOW,
    finished_at: NOW,
    comment_status: null,
    comment_error: null,
    comment_url: null,
    summary: null,
    raw_output: null,
    review_status: "awaiting_review",
    findings: [],
    finding_count: 0,
    p0_count: 0,
    p1_count: 0,
    p2_count: 0,
    p3_count: 0,
    pending_count: 0,
    approved_count: 0,
    changes_requested_count: 0,
    published_count: 0,
    failed_count: 0,
    ...value,
  };
}

function finding(
  value: Partial<Finding> & Pick<Finding, "id" | "job_id" | "title">,
): Finding {
  return {
    severity: "P2",
    path: "src/example.py",
    line: 42,
    side: "RIGHT",
    body: "The current implementation does not handle the failure path.",
    suggestion: "Catch the error, preserve the original cause, and return a clear response.",
    translations: null,
    status: "pending",
    reviewer_note: null,
    github_comment_id: null,
    github_comment_url: null,
    publish_error: null,
    created_at: NOW,
    updated_at: NOW,
    ...value,
  };
}

function seedJobs(): ReviewJobDetail[] {
  return [
    job({
      id: "11111111-1111-4111-8111-111111111111",
      request: {
        repository: "randcoo/ai-factory",
        pr_number: 1,
        base_branch: "main",
        head_sha: "a".repeat(40),
        mode: "standard",
        custom_prompt: null,
        source: "github_poll",
        comment_enabled: false,
      },
      summary:
        "The authentication changes are well structured. One high-risk token-expiry issue needs attention before merge, plus two smaller follow-ups.",
      raw_output:
        '{"summary":"The authentication changes are well structured.","findings":[]}',
      findings: [
        finding({
          id: "finding-token-expiry",
          job_id: "11111111-1111-4111-8111-111111111111",
          severity: "P1",
          title: "Validate token expiry before refreshing",
          path: "src/auth/session.py",
          line: 42,
          body: "Expired access tokens are passed into the refresh flow. The refresh endpoint can accept a token that should already be invalid, extending the session beyond its intended lifetime.",
          suggestion: "Reject the request when `exp` is in the past before attempting refresh, and return the existing invalid-token response.",
          translations: {
            zh: {
              title: "刷新前验证令牌过期时间",
              body: "已过期的访问令牌被传入刷新流程，导致会话超出预期有效期。",
              suggestion: "当 exp 已过期时拒绝请求，并返回现有的无效令牌响应。",
            },
            ko: {
              title: "토큰 갱신 전 만료 시간 검증",
              body: "만료된 접근 토큰이 갱신 흐름으로 전달되어 세션이 예상보다 연장됩니다.",
              suggestion: "exp가 과거이면 요청을 거부하고 기존 잘못된 토큰 응답을 반환하세요.",
            },
          },
        }),
        finding({
          id: "finding-refresh-race",
          job_id: "11111111-1111-4111-8111-111111111111",
          severity: "P2",
          title: "Handle concurrent refresh requests",
          path: "src/auth/session.py",
          line: 88,
          status: "approved",
          reviewer_note: "Confirmed with the auth owner; include the lock fix.",
          body: "Two parallel requests can both pass the expiry check and rotate the same refresh token. The second rotation invalidates the first response.",
          suggestion: "Serialize rotation per session or use an atomic compare-and-swap on the stored token.",
        }),
        finding({
          id: "finding-docs",
          job_id: "11111111-1111-4111-8111-111111111111",
          severity: "P3",
          title: "Document the retry behavior",
          path: "docs/auth.md",
          line: 12,
          status: "published",
          github_comment_id: 912345,
          github_comment_url:
            "https://github.com/randcoo/ai-factory/pull/1#discussion_r912345",
          body: "The new retry policy is not documented, so clients cannot tell whether a failed refresh is safe to retry.",
          suggestion: "Add a short section describing retryable status codes and backoff.",
        }),
        finding({
          id: "finding-revocation-error",
          job_id: "11111111-1111-4111-8111-111111111111",
          severity: "P2",
          title: "Propagate revocation errors",
          path: "src/auth/revocation.py",
          line: 63,
          status: "failed",
          body: "A failed upstream revocation request is logged and swallowed, leaving the client to believe the token was revoked.",
          suggestion: "Return a retryable error and keep the revocation pending for a later attempt.",
          publish_error:
            "GitHub API returned 422: Validation failed for line 63 (demo)",
        }),
      ],
    }),
    job({
      id: "22222222-2222-4222-8222-222222222222",
      request: {
        repository: "acme/platform",
        pr_number: 418,
        base_branch: "main",
        head_sha: "b".repeat(40),
        mode: "custom",
        custom_prompt: "Focus on database migrations and rollout safety.",
        source: "api",
        comment_enabled: false,
      },
      summary:
        "No blocking issues found. The migration uses an additive, backward-compatible rollout and the backfill is bounded.",
      review_status: "published",
      findings: [
        finding({
          id: "finding-index",
          job_id: "22222222-2222-4222-8222-222222222222",
          severity: "P2",
          title: "Bound the backfill batch size",
          path: "db/migrations/0042_add_audit_index.py",
          line: 27,
          status: "published",
          reviewer_note: "Approved after checking the production table size.",
          github_comment_id: 912300,
          github_comment_url:
            "https://github.com/acme/platform/pull/418#discussion_r912300",
          body: "The backfill updates every matching row in one statement, which can hold locks for too long on a large table.",
          suggestion: "Process rows in batches and checkpoint the last processed primary key.",
        }),
      ],
    }),
    job({
      id: "33333333-3333-4333-8333-333333333333",
      status: "running",
      attempts: 1,
      finished_at: null,
      request: {
        repository: "nexa-labs/worker",
        pr_number: 96,
        base_branch: "main",
        head_sha: "c".repeat(40),
        mode: "standard",
        custom_prompt: null,
        source: "github_poll",
        comment_enabled: false,
      },
      summary: null,
    }),
    job({
      id: "44444444-4444-4444-8444-444444444444",
      status: "queued",
      attempts: 0,
      started_at: null,
      finished_at: null,
      request: {
        repository: "nexa-labs/console",
        pr_number: 131,
        base_branch: "main",
        head_sha: "d".repeat(40),
        mode: "standard",
        custom_prompt: null,
        source: "github_poll",
        comment_enabled: false,
      },
      summary: null,
    }),
  ];
}

function syncJob(value: ReviewJobDetail): ReviewJobDetail {
  const findings = value.findings;
  const count = (status: FindingStatus) =>
    findings.filter((item) => item.status === status).length;
  const severityCount = (severity: Finding["severity"]) =>
    findings.filter((item) => item.severity === severity).length;

  let reviewStatus: ReviewStatus = "awaiting_review";
  if (findings.length === 0) {
    reviewStatus = "awaiting_review";
  } else if (count("failed") > 0) {
    reviewStatus = "partial_failed";
  } else if (count("published") === findings.length) {
    reviewStatus = "published";
  } else if (count("pending") > 0) {
    reviewStatus = "awaiting_review";
  } else if (count("changes_requested") > 0) {
    reviewStatus = "changes_requested";
  } else {
    reviewStatus = "approved";
  }

  return {
    ...value,
    finding_count: findings.length,
    p0_count: severityCount("P0"),
    p1_count: severityCount("P1"),
    p2_count: severityCount("P2"),
    p3_count: severityCount("P3"),
    pending_count: count("pending"),
    approved_count: count("approved"),
    changes_requested_count: count("changes_requested"),
    published_count: count("published"),
    failed_count: count("failed"),
    review_status: reviewStatus,
    updated_at: new Date().toISOString(),
  };
}

export function createDemoApi(): AgentRunnerApi {
  let jobs = seedJobs().map(syncJob);
  let remediationRuns: RemediationRun[] = [];

  const findJob = (jobId: string) => {
    const value = jobs.find((item) => item.id === jobId);
    if (!value) throw new Error("Review job not found");
    return value;
  };

  const findFinding = (findingId: string) => {
    for (const item of jobs) {
      const value = item.findings.find((entry) => entry.id === findingId);
      if (value) return { job: item, finding: value };
    }
    throw new Error("Finding not found");
  };

  const publish = (jobId: string, findingId?: string) => {
    const value = findJob(jobId);
    const approved = value.findings.filter(
      (item) =>
        item.status === "approved" &&
        (!findingId || item.id === findingId),
    );
    for (const item of approved) {
      item.status = "published";
      item.github_comment_id = 900000 + jobs.indexOf(value);
      item.github_comment_url = `https://github.com/${value.request.repository}/pull/${value.request.pr_number}#discussion_r${item.github_comment_id}`;
      item.publish_error = null;
      item.updated_at = new Date().toISOString();
    }
    jobs = jobs.map((item) => (item.id === jobId ? syncJob(item) : item));
    return { claimed: approved.length, published: approved.length, failed: 0 };
  };

  return {
    listJobs: async () => clone(jobs),
    getWorkerStatus: async () => {
      const running = jobs.filter((item) => item.status === "running");
      const busy = Math.min(2, running.length);
      return {
        configured: 2,
        alive: 2,
        idle: 2 - busy,
        busy,
        queued_jobs: jobs.filter((item) => item.status === "queued").length,
        running_jobs: running.length,
        workers: [0, 1].map((index) => ({
          name: `review-worker-${index + 1}`,
          status: index < busy ? "busy" : "idle",
          job_id: running[index]?.id ?? null,
        })),
      };
    },
    getJob: async (jobId) => clone(findJob(jobId)),
    createReview: async (input: CreateReviewInput) => {
      const id = crypto.randomUUID();
      const created = job({
        id,
        status: "queued",
        attempts: 0,
        started_at: null,
        finished_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        request: {
          repository: input.repository,
          pr_number: input.pr_number,
          base_branch: input.base_branch,
          head_sha: input.head_sha,
          mode: input.mode,
          custom_prompt: input.custom_prompt || null,
          source: "api",
          comment_enabled: false,
        },
      });
      jobs = [syncJob(created), ...jobs];
      return { id, status: "queued" };
    },
    updateFinding: async (findingId, update) => {
      const { job: parent, finding: current } = findFinding(findingId);
      Object.assign(current, update, {
        status: "pending",
        updated_at: new Date().toISOString(),
      });
      jobs = jobs.map((item) => (item.id === parent.id ? syncJob(item) : item));
      return clone(current);
    },
    decideFinding: async (findingId, decision, reviewerNote) => {
      const { job: parent, finding: current } = findFinding(findingId);
      current.status = decision === "request_changes" ? "changes_requested" : decision;
      current.reviewer_note = reviewerNote || null;
      current.updated_at = new Date().toISOString();
      jobs = jobs.map((item) => (item.id === parent.id ? syncJob(item) : item));
      return clone(current);
    },
    publishFinding: async (findingId) => {
      const { finding: current } = findFinding(findingId);
      current.status = "approved";
      current.updated_at = new Date().toISOString();
      return publish(current.job_id, findingId);
    },
    publishJob: async (jobId) => publish(jobId),
    retryFailed: async (jobId) => {
      const value = findJob(jobId);
      const failed = value.findings.filter((item) => item.status === "failed");
      for (const item of failed) {
        item.status = "approved";
        item.publish_error = null;
      }
      jobs = jobs.map((item) => (item.id === jobId ? syncJob(item) : item));
      const result = publish(jobId);
      return { ...result, retried: failed.length };
    },
    requestChanges: async (jobId) => {
      const value = findJob(jobId);
      return {
        id: 910000 + jobs.indexOf(value),
        html_url: `https://github.com/${value.request.repository}/pull/${value.request.pr_number}#review-910000`,
        event: "COMMENT",
        fallback: "self_authored_comment",
        already_requested: false,
      };
    },
    startRemediation: async (jobId, requiredChecks) => {
      const existing = remediationRuns.find((run) => run.job_id === jobId);
      if (existing) return clone(existing);
      const parent = findJob(jobId);
      const now = new Date().toISOString();
      const run: RemediationRun = {
        id: crypto.randomUUID(),
        workspace_id: "demo-workspace",
        job_id: jobId,
        actor_user_id: "demo-user",
        max_rounds: 2,
        round_count: 1,
        status: "awaiting_checks",
        findings_snapshot: parent.findings.map((finding) => ({
          id: finding.id,
          severity: finding.severity,
          title: finding.title,
          path: finding.path,
          line: finding.line,
          status: finding.status,
        })),
        base_branch: parent.request.base_branch,
        source_head_sha: parent.request.head_sha ?? "0".repeat(40),
        head_sha: "a".repeat(40),
        branch_name: `nexa/remediation/${crypto.randomUUID()}`,
        pr_number: 4200 + remediationRuns.length,
        pr_url: `https://github.com/${parent.request.repository}/pull/${4200 + remediationRuns.length}`,
        required_checks: [...requiredChecks],
        worker_name: null,
        lease_expires_at: null,
        error: null,
        merged_at: null,
        created_at: now,
        updated_at: now,
      };
      remediationRuns = [run, ...remediationRuns];
      return clone(run);
    },
    getRemediation: async (runId) => {
      const run = remediationRuns.find((item) => item.id === runId);
      if (!run) throw new Error("Remediation run not found");
      return clone(run);
    },
    listRemediation: async (jobId) => clone(remediationRuns.filter((run) => run.job_id === jobId)),
  };
}
