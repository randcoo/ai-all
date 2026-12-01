import { Badge, SeverityBadge, StatusBadge } from "../../../shared/components/Badge";
import { Icon } from "../../../shared/components/Icon";
import {
  findingCopy,
  findingStatusLabelsByLanguage,
  localizedFinding,
  severityDescriptionsByLanguage,
} from "../i18n";
import type { Finding, ReviewLanguage } from "../types";

interface FindingCardProps {
  finding: Finding;
  language: ReviewLanguage;
  busy: boolean;
  onEdit: (finding: Finding) => void;
  onDecision: (
    finding: Finding,
    decision: "approved" | "rejected" | "request_changes",
  ) => void;
  onPublish: (finding: Finding) => void;
}

export function FindingCard({
  finding,
  language,
  busy,
  onEdit,
  onDecision,
  onPublish,
}: FindingCardProps) {
  const readOnly = finding.status === "published" || finding.status === "publishing";
  const copy = findingCopy[language];
  const { content, fallback } = localizedFinding(finding, language);

  return (
    <article className={`finding-card finding-${finding.severity.toLowerCase()}`}>
      <div className="finding-topline">
        <div className="finding-badges">
          <SeverityBadge severity={finding.severity} />
          <StatusBadge status={finding.status} />
          {fallback && <Badge tone="neutral" className="translation-fallback">{copy.fallback}</Badge>}
        </div>
        <span className="finding-id" title={finding.id}>
          {finding.id.slice(0, 12)}
        </span>
      </div>

      <h3>{content.title}</h3>
      <div className="finding-location">
        <Icon name="git" size={14} />
        <code>{finding.path}:{finding.line}</code>
        <Badge>{finding.side}</Badge>
      </div>
      <p className="severity-help">
        {severityDescriptionsByLanguage[language][finding.severity]}
      </p>

      <div className="finding-section">
        <span className="finding-label">{copy.problem}</span>
        <p>{content.body}</p>
      </div>
      <div className="finding-section suggestion">
        <span className="finding-label">{copy.suggestion}</span>
        <p>{content.suggestion}</p>
      </div>

      {finding.reviewer_note && (
        <div className="reviewer-note">
          <Icon name="message" size={15} />
          <div>
            <strong>{copy.reviewerNote}</strong>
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

      {readOnly && (
        <p className="terminal-state">
          {finding.status === "published"
            ? copy.publishedTerminal
            : copy.publishingTerminal}
        </p>
      )}

      {finding.evidence && finding.evidence.length > 0 && (
        <div className="finding-section">
          <span className="finding-label">{copy.evidence}</span>
          <ul className="finding-evidence">
            {finding.evidence.map((item) => (
              <li key={item.excerpt_id}>
                <code>{item.path}:{item.start_line}-{item.end_line}</code>
                <p>{item.explanation}</p>
              </li>
            ))}
          </ul>
        </div>
      )}

      {finding.sources && finding.sources.length > 0 && (
        <details className="finding-lineage">
          <summary>{copy.sourceLineage} ({finding.sources.length})</summary>
          <ul>
            {finding.sources.map((source) => (
              <li key={source.task_finding_id}>
                <code>{source.task_finding_id.slice(0, 12)}</code>
                <span>{source.decision}</span>
                {source.rationale && <p>{source.rationale}</p>}
              </li>
            ))}
          </ul>
        </details>
      )}

      <footer className="finding-actions">
        <span className="finding-status-text">
          {findingStatusLabelsByLanguage[language][finding.status]}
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
                {copy.edit}
              </button>
              {finding.status !== "rejected" && (
                <button
                  className="button button-ghost button-small"
                  onClick={() => onDecision(finding, "rejected")}
                  disabled={busy}
                >
                  <Icon name="x" size={14} />
                  {copy.reject}
                </button>
              )}
              {finding.status !== "changes_requested" && (
                <button
                  className="button button-ghost button-small"
                  onClick={() => onDecision(finding, "request_changes")}
                  disabled={busy}
                >
                  <Icon name="alert" size={14} />
                  {copy.requestChanges}
                </button>
              )}
              {finding.status !== "approved" && (
                <button
                  className="button button-approve button-small"
                  onClick={() => onDecision(finding, "approved")}
                  disabled={busy}
                >
                  <Icon name="check" size={14} />
                  {copy.approve}
                </button>
              )}
              <button
                className="button button-primary button-small"
                onClick={() => onPublish(finding)}
                disabled={busy}
              >
                <Icon name="send" size={14} />
                {copy.approveAndPublish}
              </button>
            </>
          )}
          {finding.github_comment_url && (
            <a
              className="button button-ghost button-small"
              href={finding.github_comment_url}
              target="_blank"
              rel="noreferrer"
            >
              {copy.viewComment}
              <Icon name="external" size={13} />
            </a>
          )}
        </div>
      </footer>
    </article>
  );
}
