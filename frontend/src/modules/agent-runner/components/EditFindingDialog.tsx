import { useState, type FormEvent } from "react";
import { Modal } from "../../../shared/components/Modal";
import { Icon } from "../../../shared/components/Icon";
import type { AgentRunnerApi, Finding, FindingUpdate, Severity, Side } from "../types";

interface EditFindingDialogProps {
  api: AgentRunnerApi;
  finding: Finding;
  onClose: () => void;
  onSaved: () => Promise<void>;
}

export function EditFindingDialog({
  api,
  finding,
  onClose,
  onSaved,
}: EditFindingDialogProps) {
  const [severity, setSeverity] = useState<Severity>(finding.severity);
  const [title, setTitle] = useState(finding.title);
  const [path, setPath] = useState(finding.path);
  const [line, setLine] = useState(String(finding.line));
  const [side, setSide] = useState<Side>(finding.side);
  const [body, setBody] = useState(finding.body);
  const [suggestion, setSuggestion] = useState(finding.suggestion);
  const [reviewerNote, setReviewerNote] = useState(finding.reviewer_note ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const normalizedPath = path.trim();
    if (
      normalizedPath.startsWith("/") ||
      normalizedPath.includes("\\") ||
      normalizedPath.split("/").some((part) => !part || part === "." || part === "..")
    ) {
      setError("Path must be a repository-relative POSIX path without '.' or '..'.");
      return;
    }
    if (Number(line) < 1) {
      setError("Line must be greater than zero.");
      return;
    }

    const update: FindingUpdate = {
      severity,
      title: title.trim(),
      path: normalizedPath,
      line: Number(line),
      side,
      body: body.trim(),
      suggestion: suggestion.trim(),
      reviewer_note: reviewerNote.trim() || null,
    };
    setSaving(true);
    try {
      await api.updateFinding(finding.id, update);
      await onSaved();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save finding");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title="Edit finding"
      description="Saving changes returns this finding to pending review."
      onClose={onClose}
      wide
    >
      <form className="modal-form" onSubmit={submit}>
        <div className="form-grid">
          <label className="field">
            <span>Priority</span>
            <select
              value={severity}
              onChange={(event) => setSeverity(event.target.value as Severity)}
            >
              <option value="P0">P0 — Critical</option>
              <option value="P1">P1 — High</option>
              <option value="P2">P2 — Medium</option>
              <option value="P3">P3 — Low</option>
            </select>
          </label>
          <label className="field">
            <span>Diff side</span>
            <select value={side} onChange={(event) => setSide(event.target.value as Side)}>
              <option value="RIGHT">RIGHT — added/context</option>
              <option value="LEFT">LEFT — deleted</option>
            </select>
          </label>
          <label className="field field-span-2">
            <span>Title</span>
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={200}
              required
            />
          </label>
          <label className="field">
            <span>File path</span>
            <input
              value={path}
              onChange={(event) => setPath(event.target.value)}
              maxLength={1024}
              required
            />
          </label>
          <label className="field">
            <span>Line</span>
            <input
              type="number"
              min="1"
              value={line}
              onChange={(event) => setLine(event.target.value)}
              required
            />
          </label>
          <label className="field field-span-2">
            <span>Problem</span>
            <textarea
              rows={4}
              value={body}
              onChange={(event) => setBody(event.target.value)}
              maxLength={10000}
              required
            />
          </label>
          <label className="field field-span-2">
            <span>Suggested fix</span>
            <textarea
              rows={3}
              value={suggestion}
              onChange={(event) => setSuggestion(event.target.value)}
              maxLength={10000}
              required
            />
          </label>
          <label className="field field-span-2">
            <span>Reviewer note (optional)</span>
            <textarea
              rows={2}
              value={reviewerNote}
              onChange={(event) => setReviewerNote(event.target.value)}
              maxLength={4000}
              placeholder="Why is this finding valid or changed?"
            />
          </label>
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        <footer className="modal-actions">
          <button type="button" className="button button-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button button-primary" disabled={saving}>
            {saving ? "Saving…" : "Save finding"}
            {!saving && <Icon name="check" size={16} />}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
