import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, SeverityBadge, StatusBadge } from "../../../shared/components/Badge";
import { Icon } from "../../../shared/components/Icon";
import { CreateReviewDialog } from "../components/CreateReviewDialog";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EditFindingDialog } from "../components/EditFindingDialog";
import { FindingCard } from "../components/FindingCard";
import { AgentRunnerApiError } from "../../../shared/api/client";
import { findingCopy, languageLabels } from "../i18n";
import {
  formatDate,
  jobStatusLabels,
  pluralize,
  reviewStatusLabels,
  shortSha,
} from "../format";
import type {
  AgentRunnerApi,
  Finding,
  RemediationRun,
  ReviewJob,
  ReviewJobDetail,
  ReviewLanguage,
  Severity,
  WorkerPoolStatus,
} from "../types";

interface ConfirmationAction {
  title: string;
  description: string;
  confirmLabel: string;
  run: () => Promise<void>;
}

function errorMessage(cause: unknown, fallback: string): string {
  if (cause instanceof AgentRunnerApiError) {
    return `${cause.detail} (${cause.code}, HTTP ${cause.status})`;
  }
  return cause instanceof Error ? cause.message : fallback;
}

function isConflict(cause: unknown): boolean {
  return cause instanceof AgentRunnerApiError && (cause.status === 409 || cause.status === 428);
}

interface AgentRunnerPageProps {
  api: AgentRunnerApi;
  demo: boolean;
  reviewEnabled?: boolean;
  masterEnabled?: boolean;
}

export function AgentRunnerPage({ api, demo, reviewEnabled = true, masterEnabled = true }: AgentRunnerPageProps) {
  const [jobs, setJobs] = useState<ReviewJob[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReviewJobDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [jobStatus, setJobStatus] = useState("all");
  const [findingStatus, setFindingStatus] = useState("all");
  const [severity, setSeverity] = useState("all");
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<Finding | null>(null);
  const [busyFinding, setBusyFinding] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [findingLanguage, setFindingLanguage] = useState<ReviewLanguage>("en");
  const [publishLanguage, setPublishLanguage] = useState<ReviewLanguage>("en");
  const [workerStatus, setWorkerStatus] = useState<WorkerPoolStatus | null>(null);
  const [remediation, setRemediation] = useState<RemediationRun[]>([]);
  const [remediationChecks, setRemediationChecks] = useState("ci");
  const [remediationBusy, setRemediationBusy] = useState(false);
  const [confirmation, setConfirmation] = useState<ConfirmationAction | null>(null);
  const detailRequest = useRef(0);

  const loadJobs = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const data = await api.listJobs();
        setJobs(data);
        setSelectedId((current) =>
          current && data.some((item) => item.id === current)
            ? current
            : data[0]?.id ?? null,
        );
      } catch (cause) {
        setJobs([]);
        setDetail(null);
        setError(errorMessage(cause, "Could not load reviews"));
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [api],
  );

  const loadDetail = useCallback(
    async (jobId: string, silent = false) => {
      const request = ++detailRequest.current;
      if (!silent) setDetailLoading(true);
      try {
        const latest = await api.getJob(jobId);
        if (request === detailRequest.current) setDetail(latest);
      } catch (cause) {
        if (request !== detailRequest.current) return;
        setDetail(null);
        setEditing(null);
        setError(errorMessage(cause, "Could not load review"));
      } finally {
        if (!silent && request === detailRequest.current) setDetailLoading(false);
      }
    },
    [api],
  );

  const loadWorkerStatus = useCallback(async () => {
    try {
      setWorkerStatus(await api.getWorkerStatus());
    } catch {
      setWorkerStatus(null);
    }  }, [api]);

  useEffect(() => {
    void loadJobs();
    void loadWorkerStatus();
  }, [loadJobs, loadWorkerStatus]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void loadWorkerStatus();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [loadWorkerStatus]);

  useEffect(() => {
    setDetail(null);
    setEditing(null);
    setRemediation([]);
    if (selectedId) void loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    api
      .listRemediation(selectedId)
      .then((runs) => {
        if (!cancelled) setRemediation(runs);
      })
      .catch(() => {
        if (!cancelled) setRemediation([]);
      });
    return () => {
      cancelled = true;
    };
  }, [api, selectedId, detail?.status]);

  const hasActiveJobs = jobs.some(
    (item) => item.status === "queued" || item.status === "running" || item.status === "aggregating",
  );
  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = window.setInterval(() => {
      void loadJobs(true);
      if (selectedId) void loadDetail(selectedId, true);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs, loadJobs, loadDetail, selectedId]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 5000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const refreshAll = useCallback(async () => {
    await Promise.all([
      loadJobs(true),
      loadWorkerStatus(),
      selectedId ? loadDetail(selectedId, true) : Promise.resolve(),
    ]);
  }, [loadJobs, loadWorkerStatus, loadDetail, selectedId]);

  const filteredJobs = useMemo(() => {
    const term = query.trim().toLowerCase();
    return jobs.filter((item) => {
      const matchesQuery =
        !term ||
        item.request.repository.toLowerCase().includes(term) ||
        String(item.request.pr_number).includes(term) ||
        item.id.toLowerCase().includes(term);
      const matchesStatus = jobStatus === "all" || item.status === jobStatus;
      return matchesQuery && matchesStatus;
    });
  }, [jobs, query, jobStatus]);

  const filteredFindings = useMemo(() => {
    if (!detail) return [];
    return detail.findings.filter((item) => {
      const matchesStatus =
        findingStatus === "all" || item.status === findingStatus;
      const matchesSeverity =
        severity === "all" || item.severity === severity;
      return matchesStatus && matchesSeverity;
    });
  }, [detail, findingStatus, severity]);

  const decide = async (
    finding: Finding,
    decision: "approved" | "rejected" | "request_changes",
  ) => {
    setBusyFinding(finding.id);
    setError(null);
    try {
      await api.decideFinding(finding.id, decision, undefined, finding.etag);
      setNotice(
        decision === "request_changes"
          ? "Changes requested."
          : `Finding ${decision}.`,
      );
      await refreshAll();
    } catch (cause) {
      const message = errorMessage(cause, "Could not update finding");
      if (isConflict(cause)) {
        await refreshAll();
        setError(`${message} Latest version loaded. Review it before retrying the decision.`);
      } else {
        setError(message);
      }
    } finally {
      setBusyFinding(null);
    }
  };

  const publish = (retry = false) => {
    if (!detail) return;
    setConfirmation({
      title: retry ? "Retry failed publications?" : "Publish approved findings?",
      description: retry
        ? "Retry all failed inline comments for this review. Successful comments will not be duplicated."
        : `Publish ${pluralize(detail.approved_count, "approved finding")} in ${languageLabels[publishLanguage]} as inline comments on GitHub.`,
      confirmLabel: retry ? "Retry" : "Publish",
      run: async () => {
        setPublishing(true);
        setError(null);
        try {
          const result = retry
            ? await api.retryFailed(detail.id, publishLanguage)
            : await api.publishJob(detail.id, publishLanguage);
          setNotice(
            `${result.published} published${result.failed ? `, ${result.failed} failed` : ""}.`,
          );
          await refreshAll();
        } catch (cause) {
          setError(errorMessage(cause, "Could not publish findings"));
        } finally {
          setPublishing(false);
        }
      },
    });
  };

  const publishOne = (finding: Finding) => {
    setConfirmation({
      title: "Approve and publish this finding?",
      description: `Publish this finding in ${languageLabels[publishLanguage]} as an inline comment on GitHub.`,
      confirmLabel: "Approve + publish",
      run: async () => {
        setBusyFinding(finding.id);
        setError(null);
        try {
          const result = await api.publishFinding(finding.id, publishLanguage);
          setNotice(
            `${result.published} published${result.failed ? `, ${result.failed} failed` : ""}.`,
          );
          await refreshAll();
        } catch (cause) {
          setError(errorMessage(cause, "Could not publish finding"));
        } finally {
          setBusyFinding(null);
        }
      },
    });
  };

  const submitRequestChanges = () => {
    if (!detail) return;
    setConfirmation({
      title: "Submit a changes-requested review?",
      description: `Submit a GitHub review for ${detail.changes_requested_count} findings. Self-authored PRs are posted as a comment review instead.`,
      confirmLabel: "Submit review",
      run: async () => {
        setPublishing(true);
        setError(null);
        try {
          const result = await api.requestChanges(detail.id, publishLanguage);
          setNotice(
            result.fallback === "self_authored_comment"
              ? "Self-authored PR: posted as a comment review."
              : "Changes requested on PR.",
          );
          await refreshAll();
        } catch (cause) {
          setError(errorMessage(cause, "Could not request changes"));
        } finally {
          setPublishing(false);
        }
      },
    });
  };

  const startRemediation = async () => {
    if (!detail) return;
    const checks = remediationChecks
      .split(",")
      .map((name) => name.trim())
      .filter(Boolean);
    if (checks.length === 0) {
      setError("Add at least one required check name before starting remediation.");
      return;
    }
    setRemediationBusy(true);
    setError(null);
    try {
      const run = await api.startRemediation(detail.id, checks);
      setRemediation((current) => [run, ...current.filter((item) => item.id !== run.id)]);
      setNotice("Remediation run queued. Nexa will open a fix PR and wait for required checks.");
    } catch (cause) {
      setError(errorMessage(cause, "Could not start remediation"));
    } finally {
      setRemediationBusy(false);
    }
  };

  const stats = {
    total: jobs.length,
    awaiting: jobs.filter((item) => item.review_status === "awaiting_review").length,
    approved: jobs.reduce((sum, item) => sum + item.approved_count, 0),
    published: jobs.reduce((sum, item) => sum + item.published_count, 0),
    failed: jobs.reduce((sum, item) => sum + item.failed_count, 0),
  };

  return (
    <div className="agent-runner-page">
      <header className="page-header">
        <div>
          <span className="eyebrow"><Icon name="bot" size={14} /> Agent Runner</span>
          <h1>PR Reviews</h1>
          <p>Structured agent findings with a human approval gate.</p>
        </div>
        <div className="page-header-actions">
          <button className="button button-secondary" onClick={() => void refreshAll()}>
            <Icon name="refresh" size={16} className={loading ? "spin" : ""} />
            Refresh
          </button>
          {demo && api.createReview && (
          <button className="button button-primary" disabled={!reviewEnabled} onClick={() => setCreateOpen(true)}>
            <Icon name="plus" size={16} />
            New review
          </button>
          )}
          {!demo && (
            <span className="muted">Reviews are created through the API, GitHub polling, or Webhooks.</span>
          )}
        </div>
      </header>

      {demo && (
        <div className="demo-banner">
          <Icon name="sparkles" size={18} />
          <div>
            <strong>Interactive demo</strong>
            <span>Try approving, rejecting, publishing, and retrying findings. No data leaves this browser.</span>
          </div>
          <Badge tone="purple">Sample data</Badge>
        </div>
      )}

      {!masterEnabled && (
        <div className="page-notice" role="status">
          Agent Runner is disabled. Existing Jobs and Findings remain available; enable the module in Settings to create or execute new Reviews.
        </div>
      )}
      {!reviewEnabled && (
        <div className="page-notice" role="status">
          Review execution is disabled. Existing Jobs and Findings remain available; enable the Review Feature Flag in Settings to create a new Review.
        </div>
      )}

      {error && (
        <div className="page-error" role="alert">
          <Icon name="alert" size={18} />
          <span>{error}</span>
          <button className="icon-button" onClick={() => setError(null)} aria-label="Dismiss error">
            <Icon name="x" size={16} />
          </button>
        </div>
      )}
      {notice && (
        <div className="page-notice" role="status">
          <Icon name="check" size={17} />
          {notice}
        </div>
      )}

      <section className="stats-grid" aria-label="Review statistics">
        <div className="stat-card">
          <span>Total reviews</span>
          <strong>{stats.total}</strong>
          <small>All sources</small>
        </div>
        <div className="stat-card">
          <span>Awaiting review</span>
          <strong>{stats.awaiting}</strong>
          <small>Needs a human decision</small>
        </div>
        <div className="stat-card">
          <span>Approved findings</span>
          <strong>{stats.approved}</strong>
          <small>Ready to publish</small>
        </div>
        <div className="stat-card">
          <span>Published findings</span>
          <strong>{stats.published}</strong>
          <small>Inline comments on GitHub</small>
        </div>
        <div className="stat-card">
          <span>Publish failures</span>
          <strong>{stats.failed}</strong>
          <small>Retry available</small>
        </div>
      </section>

      {workerStatus && (
        <section className="worker-status panel" aria-label="Worker status">
          <div className="worker-status-title">
            <span className="worker-status-icon"><Icon name="bot" size={17} /></span>
            <div>
              <strong>Review workers</strong>
              <span>{workerStatus.configured === undefined ? `${workerStatus.alive} online` : `${workerStatus.alive}/${workerStatus.configured} online`}</span>
            </div>
          </div>
          <div className="worker-metrics">
            <span><i className="worker-dot idle" /> Idle <strong>{workerStatus.idle}</strong></span>
            <span><i className="worker-dot busy" /> Busy <strong>{workerStatus.busy}</strong></span>
            <span>Queued <strong>{workerStatus.queued_jobs}</strong></span>
            <span>Running <strong>{workerStatus.running_jobs}</strong></span>
          </div>
          <div className="worker-list">
            {workerStatus.workers.map((worker) => (
              <span
                key={worker.name}
                className={`worker-chip ${worker.status}`}
                title={worker.job_id ? `Job ${worker.job_id}` : worker.status}
              >
                <i className="worker-dot" />
                {worker.name.replace("review-", "")}
                <small>{worker.status}</small>
              </span>
            ))}
          </div>
        </section>
      )}

      <div className="review-workspace">
        <section className="jobs-panel panel">
          <header className="panel-header">
            <div>
              <h2>Review queue</h2>
              <span>{pluralize(filteredJobs.length, "review")}</span>
            </div>
          </header>
          <div className="list-toolbar">
            <label className="search-input">
              <Icon name="search" size={16} />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search repository or PR"
                aria-label="Search reviews"
              />
            </label>
            <select
              value={jobStatus}
              onChange={(event) => setJobStatus(event.target.value)}
              aria-label="Filter by job status"
            >
              <option value="all">All statuses</option>
              <option value="queued">Queued</option>
              <option value="running">Running</option>
              <option value="aggregating">Aggregating</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
              <option value="partial_failed">Partially failed</option>
            </select>
          </div>

          <div className="job-list">
            {loading && <div className="list-empty">Loading reviews…</div>}
            {!loading && filteredJobs.length === 0 && (
              <div className="list-empty">
                <Icon name="search" size={22} />
                <strong>No matching reviews</strong>
                <span>{demo ? "Try another search or create a new review." : "Reviews appear here after the API, GitHub polling, or Webhooks creates a PostgreSQL Review Job."}</span>
              </div>
            )}
            {filteredJobs.map((item) => (
              <button
                key={item.id}
                className={`job-list-item ${selectedId === item.id ? "selected" : ""}`}
                onClick={() => setSelectedId(item.id)}
              >
                <div className="job-item-top">
                  <span className="repo-name">{item.request.repository}</span>
                  <StatusBadge status={item.status} />
                </div>
                <div className="job-pr-line">
                  <strong>#{item.request.pr_number}</strong>
                  <span>{jobStatusLabels[item.status]}</span>
                  <span className="job-time">{formatDate(item.created_at)}</span>
                </div>
                <div className="job-item-bottom">
                  <div className="severity-counts">
                    {(["P0", "P1", "P2", "P3"] as Severity[]).map((level) => {
                      const count = item[`${level.toLowerCase()}_count` as keyof ReviewJob] as number;
                      return count > 0 ? (
                        <span key={level} className={`severity-count severity-count-${level.toLowerCase()}`}>
                          {level} {count}
                        </span>
                      ) : null;
                    })}
                    {item.finding_count === 0 && <span className="muted">No findings yet</span>}
                  </div>
                  <Icon name="chevron" size={15} />
                </div>
              </button>
            ))}
          </div>
        </section>

        <section className="detail-panel panel">
          {detailLoading && !detail && <div className="detail-empty">Loading review details…</div>}
          {!detailLoading && !detail && (
            <div className="detail-empty">
              <Icon name="bot" size={30} />
              <strong>Select a review</strong>
              <span>Choose a pull request from the queue to inspect its findings.</span>
            </div>
          )}
          {detail && (
            <>
              <header className="detail-header">
                <div>
                  <div className="detail-title-line">
                    <h2>{detail.request.repository}</h2>
                    <Badge tone="neutral">#{detail.request.pr_number}</Badge>
                    <StatusBadge status={detail.status} />
                  </div>
                  <div className="detail-meta">
                    <span><Icon name="git" size={14} /> {shortSha(detail.request.head_sha)}</span>
                    <span><Icon name="clock" size={14} /> {formatDate(detail.created_at)}</span>
                    <span>
                      {detail.request.source === "github_poll"
                        ? "GitHub polling"
                        : detail.request.source === "github_webhook"
                          ? "GitHub Webhook"
                          : "API"}
                    </span>
                    <a
                      href={`https://github.com/${detail.request.repository}/pull/${detail.request.pr_number}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open PR <Icon name="external" size={12} />
                    </a>
                  </div>
                </div>
                <div className="detail-actions">
                  {detail.status === "completed" && (
                    <label className="publish-language-control">
                      <span>{findingCopy[publishLanguage].publishLanguage}</span>
                      <select
                        value={publishLanguage}
                        onChange={(event) =>
                          setPublishLanguage(event.target.value as ReviewLanguage)
                        }
                        aria-label="Publish language"
                      >
                        {(Object.keys(languageLabels) as ReviewLanguage[]).map(
                          (language) => (
                            <option key={language} value={language}>
                              {languageLabels[language]}
                            </option>
                          ),
                        )}
                      </select>
                    </label>
                  )}
                  {detail.changes_requested_count > 0 && (
                    <button
                      className="button button-secondary"
                      onClick={() => void submitRequestChanges()}
                      disabled={publishing || detail.status !== "completed"}
                    >
                      <Icon name="alert" size={15} />
                      {findingCopy[publishLanguage].requestChangesOnPr} ({detail.changes_requested_count})
                    </button>
                  )}
                  {detail.failed_count > 0 && (
                    <button
                      className="button button-secondary"
                      onClick={() => void publish(true)}
                      disabled={publishing}
                    >
                      <Icon name="retry" size={15} />
                      Retry failed ({detail.failed_count})
                    </button>
                  )}
                  {detail.approved_count > 0 && (
                    <button
                      className="button button-primary"
                      onClick={() => void publish()}
                      disabled={publishing || detail.status !== "completed"}
                    >
                      <Icon name="send" size={15} />
                      Publish approved ({detail.approved_count})
                    </button>
                  )}
                </div>
              </header>

              {detail.status === "running" || detail.status === "queued" || detail.status === "aggregating" ? (
                <div className="progress-card">
                  <span className="spinner" />
                  <div>
                    <strong>{detail.status === "queued" ? "Waiting for a worker" : detail.status === "aggregating" ? "Synthesis is validating findings" : "Reviewers are inspecting this PR"}</strong>
                    <p>Cloning the PR head, inspecting the diff, and validating structured output.</p>
                  </div>
                  <Badge tone="info">{detail.status.replaceAll("_", " ")}</Badge>
                </div>
              ) : null}

              {(detail.status === "failed" || detail.status === "partial_failed") && (
                <div className="detail-error" role="alert">
                  <Icon name="alert" size={19} />
                  <div><strong>{detail.status === "partial_failed" ? "Review partially failed" : "Review failed"}</strong><p>{detail.error ?? "One or more required Review Tasks failed. Existing Findings remain available for human review."}</p></div>
                </div>
              )}

              {detail.summary && (
                <div className="summary-card">
                  <span className="section-kicker"><Icon name="sparkles" size={14} /> Agent summary</span>
                  <p>{detail.summary}</p>
                  <div className="review-status-line">
                    <span>Review status</span>
                    <StatusBadge status={detail.review_status} />
                    <span className="muted">{reviewStatusLabels[detail.review_status]}</span>
                  </div>
                </div>
              )}

              <div className="findings-header">
                <div>
                  <h3>Findings</h3>
                  <span>{pluralize(detail.findings.length, "actionable issue")}</span>
                </div>
                <div className="findings-controls">
                  <div className="language-tabs" role="tablist" aria-label="Finding language">
                    {(Object.keys(languageLabels) as ReviewLanguage[]).map(
                      (language) => (
                        <button
                          key={language}
                          type="button"
                          role="tab"
                          aria-selected={findingLanguage === language}
                          className={findingLanguage === language ? "active" : ""}
                          onClick={() => setFindingLanguage(language)}
                        >
                          {languageLabels[language]}
                        </button>
                      ),
                    )}
                  </div>
                  <div className="finding-filters">
                    <select
                      value={severity}
                      onChange={(event) => setSeverity(event.target.value)}
                      aria-label="Filter findings by severity"
                    >
                      <option value="all">All priorities</option>
                      <option value="P0">P0</option>
                      <option value="P1">P1</option>
                      <option value="P2">P2</option>
                      <option value="P3">P3</option>
                    </select>
                    <select
                      value={findingStatus}
                      onChange={(event) => setFindingStatus(event.target.value)}
                      aria-label="Filter findings by status"
                    >
                      <option value="all">All decisions</option>
                      <option value="pending">Pending</option>
                      <option value="approved">Approved</option>
                      <option value="rejected">Rejected</option>
                      <option value="changes_requested">Changes requested</option>
                      <option value="published">Published</option>
                      <option value="failed">Failed</option>
                    </select>
                  </div>
                </div>
              </div>

              <div className="findings-list">
                {detail.status === "completed" && detail.findings.length === 0 && (
                  <div className="findings-empty">
                    <Icon name="check" size={24} />
                    <strong>No actionable findings</strong>
                    <span>Qoder completed the review without reporting an issue.</span>
                  </div>
                )}
                {detail.findings.length > 0 && filteredFindings.length === 0 && (
                  <div className="findings-empty">
                    <Icon name="search" size={22} />
                    <strong>No findings match these filters</strong>
                  </div>
                )}
                {filteredFindings.map((finding) => (
                  <FindingCard
                    key={finding.id}
                    finding={finding}
                    language={findingLanguage}
                    busy={busyFinding === finding.id}
                    onEdit={setEditing}
                    onDecision={(item, decision) => void decide(item, decision)}
                    onPublish={(item) => void publishOne(item)}
                  />
                ))}
              </div>

              {detail.raw_output && (
                <details className="raw-output">
                  <summary>Raw structured output</summary>
                  <pre>{detail.raw_output}</pre>
                </details>
              )}

              <section className="remediation-panel" aria-label="Findings remediation">
                <div className="findings-header">
                  <div>
                    <h3>Remediation</h3>
                    <span>
                      Open a Nexa fix PR against automation-created pull requests, re-review it, and merge once the
                      required checks pass. Rounds are capped at two.
                    </span>
                  </div>
                </div>
                {remediation.length === 0 ? (
                  <div className="findings-empty">
                    <Icon name="bot" size={22} />
                    <strong>No remediation run</strong>
                    <span>
                      {detail.request.source === "github_poll"
                        ? "Start a remediation run once this review is complete."
                        : "Only automation-created pull requests are eligible for remediation."}
                    </span>
                    {detail.status === "completed" && (
                      <div className="remediation-start">
                        <label>
                          <span>Required checks</span>
                          <input
                            aria-label="Required check names"
                            value={remediationChecks}
                            onChange={(event) => setRemediationChecks(event.target.value)}
                            placeholder="ci, lint"
                          />
                        </label>
                        <button
                          className="button button-secondary"
                          onClick={() => void startRemediation()}
                          disabled={remediationBusy}
                        >
                          <Icon name="bot" size={15} />
                          Start remediation
                        </button>
                      </div>
                    )}
                  </div>
                ) : (
                  <ul className="remediation-list">
                    {remediation.map((run) => (
                      <li key={run.id} className="remediation-run">
                        <div className="remediation-run-head">
                          <Badge tone={run.status === "merged" ? "success" : run.status === "failed" ? "danger" : "info"}>
                            {run.status.replaceAll("_", " ")}
                          </Badge>
                          <span className="muted">
                            Round {run.round_count} of {run.max_rounds}
                          </span>
                          {run.pr_url && (
                            <a href={run.pr_url} target="_blank" rel="noreferrer">
                              Open remediation PR <Icon name="external" size={12} />
                            </a>
                          )}
                        </div>
                        <div className="remediation-run-meta">
                          {run.required_checks?.length ? (
                            <span>Required checks: {run.required_checks.join(", ")}</span>
                          ) : null}
                          {run.error && <span className="error-text">{run.error}</span>}
                          {run.merged_at && <span>Merged {formatDate(run.merged_at)}</span>}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}
        </section>
      </div>

      {confirmation && (
        <ConfirmDialog
          title={confirmation.title}
          description={confirmation.description}
          confirmLabel={confirmation.confirmLabel}
          onClose={() => setConfirmation(null)}
          onConfirm={() => {
            const action = confirmation;
            setConfirmation(null);
            void action.run();
          }}
        />
      )}

      {createOpen && api.createReview && (
        <CreateReviewDialog
          api={{ ...api, createReview: api.createReview }}
          onClose={() => setCreateOpen(false)}
          onCreated={refreshAll}
        />
      )}
      {editing && (
        <EditFindingDialog
          api={api}
          finding={editing}
          onClose={() => setEditing(null)}
          onSaved={refreshAll}
          onRefresh={async () => {
            const latest = await api.getJob(editing.job_id);
            return latest.findings.find((item) => item.id === editing.id);
          }}
        />
      )}
    </div>
  );
}
