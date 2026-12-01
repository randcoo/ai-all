import type { FindingStatus, JobStatus, ReviewStatus, Severity } from "./types";

export const severityDescriptions: Record<Severity, string> = {
  P0: "Critical — must fix before merge",
  P1: "High — should fix before merge",
  P2: "Medium — fix soon",
  P3: "Low — optional improvement",
};

export const jobStatusLabels: Record<JobStatus, string> = {
  queued: "Queued",
  running: "Running",
  aggregating: "Aggregating",
  completed: "Completed",
  failed: "Failed",
  partial_failed: "Partially failed",
};

export const reviewStatusLabels: Record<ReviewStatus, string> = {
  pending: "Pending",
  awaiting_review: "Awaiting review",
  approved: "Approved",
  changes_requested: "Changes requested",
  published: "Published",
  partial_failed: "Partially failed",
};

export const findingStatusLabels: Record<FindingStatus, string> = {
  pending: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  changes_requested: "Changes requested",
  publishing: "Publishing",
  published: "Published",
  failed: "Publish failed",
};

export function formatDate(value: string | null): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function shortSha(value: string | null): string {
  return value ? value.slice(0, 8) : "—";
}

export function pluralize(count: number, singular: string, plural = `${singular}s`) {
  return `${count} ${count === 1 ? singular : plural}`;
}
