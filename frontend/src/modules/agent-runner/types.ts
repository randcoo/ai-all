export type Severity = "P0" | "P1" | "P2" | "P3";
export type Side = "LEFT" | "RIGHT";
export type JobStatus = "queued" | "running" | "completed" | "failed";
export type ReviewStatus =
  | "pending"
  | "awaiting_review"
  | "approved"
  | "published"
  | "partial_failed";
export type FindingStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "publishing"
  | "published"
  | "failed";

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
  published_count: number;
  failed_count: number;
}

export interface Finding {
  id: string;
  job_id: string;
  severity: Severity;
  title: string;
  path: string;
  line: number;
  side: Side;
  body: string;
  suggestion: string;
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
  >
>;

export interface PublishResult {
  claimed: number;
  published: number;
  failed: number;
  retried?: number;
}

export interface AgentRunnerApi {
  listJobs(): Promise<ReviewJob[]>;
  getJob(jobId: string): Promise<ReviewJobDetail>;
  createReview(input: CreateReviewInput): Promise<{ id: string; status: string }>;
  updateFinding(findingId: string, update: FindingUpdate): Promise<Finding>;
  decideFinding(
    findingId: string,
    decision: "approved" | "rejected",
    reviewerNote?: string,
  ): Promise<Finding>;
  publishJob(jobId: string): Promise<PublishResult>;
  retryFailed(jobId: string): Promise<PublishResult>;
}
