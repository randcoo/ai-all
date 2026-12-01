import { useState, type FormEvent } from "react";
import { Modal } from "../../../shared/components/Modal";
import { Icon } from "../../../shared/components/Icon";
import type { AgentRunnerApi, Finding, FindingUpdate, Severity, Side } from "../types";

interface EditFindingDialogProps {
  api: AgentRunnerApi;
  finding: Finding;
  onClose: () => void;
  onSaved: () => Promise<void>;
  onRefresh: () => Promise<Finding | undefined>;
}

export function EditFindingDialog({
  api,
  finding,
  onClose,
  onSaved,
  onRefresh,
}: EditFindingDialogProps) {
  const [severity, setSeverity] = useState<Severity>(finding.severity);
  const [title, setTitle] = useState(finding.title);
  const [path, setPath] = useState(finding.path);
  const [line, setLine] = useState(String(finding.line));
  const [side, setSide] = useState<Side>(finding.side);
  const [body, setBody] = useState(finding.body);
  const [suggestion, setSuggestion] = useState(finding.suggestion);
  const [reviewerNote, setReviewerNote] = useState(finding.reviewer_note ?? "");
  const [translations, setTranslations] = useState(finding.translations ?? {});
  const [error, setError] = useState<string | null>(null);
  const [etag, setEtag] = useState(finding.etag);
  const [latestFinding, setLatestFinding] = useState<Finding | null>(null);
  const [saving, setSaving] = useState(false);

  const loadLatest = () => {
    if (!latestFinding) return;
    setSeverity(latestFinding.severity);
    setTitle(latestFinding.title);
    setPath(latestFinding.path);
    setLine(String(latestFinding.line));
    setSide(latestFinding.side);
    setBody(latestFinding.body);
    setSuggestion(latestFinding.suggestion);
    setReviewerNote(latestFinding.reviewer_note ?? "");
    setTranslations(latestFinding.translations ?? {});
    setEtag(latestFinding.etag);
    setLatestFinding(null);
    setError(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setLatestFinding(null);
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
      translations: Object.fromEntries(Object.entries(translations).flatMap(([language, value]) => {
        const translated = { title: value.title.trim(), body: value.body.trim(), suggestion: value.suggestion.trim() };
        return translated.title && translated.body && translated.suggestion ? [[language, translated]] : [];
      })),
    };
    setSaving(true);
    try {
      await api.updateFinding(finding.id, update, etag);
      await onSaved();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save finding");
      if (cause instanceof Error && "status" in cause && (cause.status === 409 || cause.status === 428)) {
        setError(`${cause.message} Your draft is preserved with its original ETag. Compare the latest version before choosing which to keep.`);
        setLatestFinding((await onRefresh()) ?? null);
      }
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
          {(["zh", "ko"] as const).map((language) => {
            const value = translations[language] ?? { title: "", body: "", suggestion: "" };
            const update = (field: "title" | "body" | "suggestion", next: string) =>
              setTranslations((current) => ({ ...current, [language]: { ...value, [field]: next } }));
            return (
              <fieldset className="field field-span-2 translation-editor" key={language}>
                <legend>{language === "zh" ? "简体中文 translation (required for approval)" : "한국어 translation (required for approval)"}</legend>
                <label className="field"><span>Title</span><input aria-label={`${language} translation title`} value={value.title} onChange={(event) => update("title", event.target.value)} maxLength={200} /></label>
                <label className="field"><span>Problem</span><textarea aria-label={`${language} translation problem`} rows={3} value={value.body} onChange={(event) => update("body", event.target.value)} maxLength={10000} /></label>
                <label className="field"><span>Suggested fix</span><textarea aria-label={`${language} translation suggestion`} rows={3} value={value.suggestion} onChange={(event) => update("suggestion", event.target.value)} maxLength={10000} /></label>
              </fieldset>
            );
          })}
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        {latestFinding && (
          <section className="conflict-comparison" aria-label="Latest finding version">
            <strong>Latest saved version</strong>
            <h3>{latestFinding.title}</h3>
            <p>{latestFinding.body}</p>
            <p>{latestFinding.suggestion}</p>
            <div className="modal-actions">
              <button type="button" className="button button-secondary" onClick={() => setLatestFinding(null)}>
                Keep my draft
              </button>
              <button type="button" className="button button-primary" onClick={loadLatest}>
                Load latest version
              </button>
            </div>
          </section>
        )}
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
