import { Badge, SeverityBadge, StatusBadge } from "../../../shared/components/Badge";
import { Icon } from "../../../shared/components/Icon";
import {
  findingStatusLabels,
  severityDescriptions,
} from "../format";
import type { Finding } from "../types";

interface FindingCardProps {
  finding: Finding;
  busy: boolean;
  onEdit: (finding: Finding) => void;
  onDecision: (finding: Finding, decision: "approved" | "rejected") => void;
}

export function FindingCard({
  finding,
  busy,
  onEdit,
  onDecision,
}: FindingCardProps) {
  const readOnly = finding.status === "published" || finding.status === "publishing";

  return (
    <article className={`finding-card finding-${finding.severity.toLowerCase()}`}>
      <div className="finding-topline">
        <div className="finding-badges">
          <SeverityBadge severity={finding.severity} />
          <StatusBadge status={finding.status} />
        </div>
        <span className="finding-id" title={finding.id}>
          {finding.id.slice(0, 12)}
        </span>
      </div>

      <h3>{finding.title}</h3>
      <div className="finding-location">
        <Icon name="git" size={14} />
        <code>{finding.path}:{finding.line}</code>
        <Badge>{finding.side}</Badge>
      </div>
      <p className="severity-help">{severityDescriptions[finding.severity]}</p>

      <div className="finding-section">
        <span className="finding-label">Problem</span>
        <p>{finding.body}</p>
      </div>
      <div className="finding-section suggestion">
        <span className="finding-label">Suggested fix</span>
        <p>{finding.suggestion}</p>
      </div>

      {finding.reviewer_note && (
        <div className="reviewer-note">
          <Icon name="message" size={15} />
          <div>
            <strong>Reviewer note</strong>
            <p>{finding.reviewer_note}</p>
          </div>
        </div>
      )}

      {finding.publish_error && (
        <div className="inline-error" role="alert">
          <Icon name="alert" size={16} />
          <span>{finding.publish_error}</span>
        </div>
      )}

      <footer className="finding-actions">
        <span className="finding-status-text">
          {findingStatusLabels[finding.status]}
        </span>
        <div className="action-group">
          {!readOnly && (
            <>
              <button
                className="button button-ghost button-small"
                onClick={() => onEdit(finding)}
                disabled={busy}
              >
                <Icon name="edit" size={14} />
                Edit
              </button>
              {finding.status !== "rejected" && (
                <button
                  className="button button-ghost button-small"
                  onClick={() => onDecision(finding, "rejected")}
                  disabled={busy}
                >
                  <Icon name="x" size={14} />
                  Reject
                </button>
              )}
              {finding.status !== "approved" && (
                <button
                  className="button button-approve button-small"
                  onClick={() => onDecision(finding, "approved")}
                  disabled={busy}
                >
                  <Icon name="check" size={14} />
                  Approve
                </button>
              )}
            </>
          )}
          {finding.github_comment_url && (
            <a
              className="button button-ghost button-small"
              href={finding.github_comment_url}
              target="_blank"
              rel="noreferrer"
            >
              View comment
              <Icon name="external" size={13} />
            </a>
          )}
        </div>
      </footer>
    </article>
  );
}
