export type Severity = "P0" | "P1" | "P2" | "P3";
export type Side = "LEFT" | "RIGHT";
export type ReviewLanguage = "en" | "zh" | "ko";
export type JobStatus = "queued" | "running" | "aggregating" | "completed" | "failed" | "partial_failed";
export type ReviewStatus =
  | "pending"
  | "awaiting_review"
  | "approved"
  | "changes_requested"
  | "published"
  | "partial_failed";
export type FindingStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "changes_requested"
  | "publishing"
  | "published"
  | "failed";

export interface LocalizedFinding {
  title: string;
  body: string;
  suggestion: string;
}

export interface ReviewRequest {
  repository: string;
  pr_number: number;
  base_branch: string;
  head_sha: string | null;
  mode: "standard" | "custom";
  custom_prompt: string | null;
  source: "api" | "github_webhook" | "github_poll";
  comment_enabled: boolean;
}

export interface ReviewJob {
  id: string;
  status: JobStatus;
  request: ReviewRequest;
  result: string | null;
  error: string | null;
  attempts: number;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
  comment_status: string | null;
  comment_error: string | null;
  comment_url: string | null;
  summary: string | null;
  raw_output: string | null;
  review_status: ReviewStatus;
  finding_count: number;
  p0_count: number;
  p1_count: number;
  p2_count: number;
  p3_count: number;
  pending_count: number;
  approved_count: number;
  changes_requested_count: number;
  published_count: number;
  failed_count: number;
}

export interface FindingEvidence {
  excerpt_id: string;
  path: string;
  start_line: number;
  end_line: number;
  explanation: string;
}

export interface FindingSource {
  task_finding_id: string;
  decision: string;
  cluster_id: string | null;
  cluster_fingerprint: string | null;
  rationale: string | null;
}

export interface Finding {
  id: string;
  job_id: string;
  etag?: string;
  issue_type?: string;
  evidence?: FindingEvidence[];
  sources?: FindingSource[];
  confidence?: number | null;
  source_type?: "synthesis" | "manual";
  synthesis_run_id?: string | null;
  severity: Severity;
  title: string;
  path: string;
  line: number;
  side: Side;
  body: string;
  suggestion: string;
  translations: Partial<Record<Exclude<ReviewLanguage, "en">, LocalizedFinding>> | null;
  status: FindingStatus;
  reviewer_note: string | null;
  github_comment_id: number | null;
  github_comment_url: string | null;
  publish_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReviewJobDetail extends ReviewJob {
  findings: Finding[];
}

export interface CreateReviewInput {
  repository: string;
  pr_number: number;
  base_branch: string;
  head_sha: string;
  mode: "standard" | "custom";
  custom_prompt?: string;
}

export type FindingUpdate = Partial<
  Pick<
    Finding,
    | "severity"
    | "title"
    | "path"
    | "line"
    | "side"
    | "body"
    | "suggestion"
    | "reviewer_note"
    | "translations"
  >
>;

export interface PublishResult {
  claimed: number;
  published: number;
  failed: number;
  retried?: number;
}

export interface WorkerStatus {
  name: string;
  status: "starting" | "idle" | "busy" | "stopped";
  job_id: string | null;
}

export interface WorkerPoolStatus {
  configured?: number;
  alive: number;
  idle: number;
  busy: number;
  queued_jobs: number;
  running_jobs: number;
  workers: WorkerStatus[];
}

/** Canonical remediation run states mirrored from the PostgreSQL state machine. */
export type RemediationStatus =
  | "queued"
  | "running"
  | "awaiting_review"
  | "awaiting_checks"
  | "blocked"
  | "merged"
  | "failed";

/**
 * A findings-driven remediation run: Nexa opens a PR against the automation-created
 * source PR, reviews it, waits for required checks, and merges. Humans never need to
 * approve the individual fixes; the merge is gated on CI plus the round limit.
 */
export interface RemediationRun {
  id: string;
  workspace_id: string;
  job_id: string;
  actor_user_id: string;
  max_rounds: number;
  round_count: number;
  status: RemediationStatus;
  findings_snapshot: FindingSummary[] | null;
  base_branch: string;
  source_head_sha: string;
  head_sha: string | null;
  branch_name: string | null;
  pr_number: number | null;
  pr_url: string | null;
  required_checks: string[] | null;
  worker_name: string | null;
  lease_expires_at: string | null;
  error: string | null;
  merged_at: string | null;
  created_at: string;
  updated_at: string;
}

/** Subset of a Finding captured in a remediation snapshot. */
export interface FindingSummary {
  id: string;
  severity: Severity;
  title: string;
  path: string;
  line: number;
  status: FindingStatus;
}

export interface AgentRunnerApi {
  listJobs(): Promise<ReviewJob[]>;
  getWorkerStatus(): Promise<WorkerPoolStatus>;
  getJob(jobId: string): Promise<ReviewJobDetail>;
  createReview?(input: CreateReviewInput): Promise<{ id: string; status: string }>;
  updateFinding(findingId: string, update: FindingUpdate, etag?: string): Promise<Finding>;
  decideFinding(
    findingId: string,
    decision: "approved" | "rejected" | "request_changes",
    reviewerNote?: string,
    etag?: string,
  ): Promise<Finding>;
  publishFinding(findingId: string, language?: ReviewLanguage): Promise<PublishResult>;
  publishJob(jobId: string, language?: ReviewLanguage): Promise<PublishResult>;
  retryFailed(jobId: string, language?: ReviewLanguage): Promise<PublishResult>;
  requestChanges(jobId: string, language?: ReviewLanguage): Promise<{
    id: number;
    html_url: string;
    event: "REQUEST_CHANGES" | "COMMENT";
    fallback: "self_authored_comment" | null;
    already_requested: boolean;
  }>;

  /** Start (or return the existing) remediation run for an automation-created Job. */
  startRemediation(jobId: string, requiredChecks: string[]): Promise<RemediationRun>;
  getRemediation(runId: string): Promise<RemediationRun>;
  listRemediation(jobId: string): Promise<RemediationRun[]>;
}
