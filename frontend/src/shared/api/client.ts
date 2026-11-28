import type {
  AgentRunnerApi,
  CreateReviewInput,
  Finding,
  FindingUpdate,
  PublishResult,
  ReviewJob,
  ReviewJobDetail,
  WorkerPoolStatus,
} from "../../modules/agent-runner/types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const API_PREFIX = "/api/agent-runner/v1";

async function request<T>(
  apiKey: string,
  path: string,
  init: RequestInit = {},
): Promise<T> {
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
    throw new Error("Cannot reach the Nexa API. Check the backend and CORS settings.");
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
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String(payload.detail)
        : typeof payload === "string"
          ? payload
          : `Request failed with HTTP ${response.status}`;
    throw new Error(detail);
  }

  return payload as T;
}

export function createAgentRunnerApi(apiKey: string): AgentRunnerApi {
  return {
    listJobs: () =>
      request<{ jobs: ReviewJob[] }>(apiKey, "/admin/jobs").then(
        (payload) => payload.jobs,
      ),
    getJob: (jobId) =>
      request<ReviewJobDetail>(
        apiKey,
        `/admin/jobs/${encodeURIComponent(jobId)}`,
      ),
    getWorkerStatus: () =>
      request<WorkerPoolStatus>(apiKey, "/admin/workers"),
    createReview: (input: CreateReviewInput) =>
      request<{ id: string; status: string }>(apiKey, "/reviews", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify(input),
      }),
    updateFinding: (findingId: string, update: FindingUpdate) =>
      request<Finding>(apiKey, `/admin/findings/${findingId}`, {
        method: "PATCH",
        body: JSON.stringify(update),
      }),
    decideFinding: (findingId, decision, reviewerNote) =>
      request<Finding>(apiKey, `/admin/findings/${findingId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision, reviewer_note: reviewerNote }),
      }),
    publishFinding: (findingId, language = "en") =>
      request<PublishResult>(
        apiKey,
        `/admin/findings/${encodeURIComponent(findingId)}/publish`,
        {
          method: "POST",
          body: JSON.stringify({ language }),
        },
      ),
    publishJob: (jobId, language = "en") =>
      request<PublishResult>(apiKey, `/admin/jobs/${jobId}/publish`, {
        method: "POST",
        body: JSON.stringify({ language }),
      }),
    retryFailed: (jobId, language = "en") =>
      request<PublishResult>(apiKey, `/admin/jobs/${jobId}/retry-failed`, {
        method: "POST",
        body: JSON.stringify({ language }),
      }),
    requestChanges: (jobId, language = "en") =>
      request<{
        id: number;
        html_url: string;
        event: "REQUEST_CHANGES" | "COMMENT";
        fallback: "self_authored_comment" | null;
        already_requested: boolean;
      }>(
        apiKey,
        `/admin/jobs/${jobId}/request-changes`,
        {
          method: "POST",
          body: JSON.stringify({ language }),
        },
      ),
  };
}
