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
}
