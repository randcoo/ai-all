import type { ReactNode } from "react";

interface BadgeProps {
  children: ReactNode;
  tone?: "neutral" | "info" | "success" | "warning" | "danger" | "purple";
  className?: string;
}

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: BadgeProps) {
  return <span className={`badge badge-${tone} ${className}`}>{children}</span>;
}

export function SeverityBadge({ severity }: { severity: string }) {
  const tone =
    severity === "P0"
      ? "danger"
      : severity === "P1"
        ? "warning"
        : severity === "P2"
          ? "info"
          : "neutral";
  return <Badge tone={tone}>{severity}</Badge>;
}

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "published" || status === "completed"
      ? "success"
      : status === "failed" || status === "partial_failed"
        ? "danger"
        : status === "running" || status === "publishing"
          ? "info"
          : status === "approved"
            ? "purple"
            : status === "rejected"
              ? "neutral"
              : "warning";
  return <Badge tone={tone}>{status.replaceAll("_", " ")}</Badge>;
}
