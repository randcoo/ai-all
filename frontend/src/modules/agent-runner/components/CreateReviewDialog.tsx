import { useState, type FormEvent } from "react";
import { Modal } from "../../../shared/components/Modal";
import { Icon } from "../../../shared/components/Icon";
import type { AgentRunnerApi, CreateReviewInput } from "../types";

interface CreateReviewDialogProps {
  api: AgentRunnerApi & Required<Pick<AgentRunnerApi, "createReview">>;
  onClose: () => void;
  onCreated: () => Promise<void>;
}

export function CreateReviewDialog({
  api,
  onClose,
  onCreated,
}: CreateReviewDialogProps) {
  const [repository, setRepository] = useState("");
  const [prNumber, setPrNumber] = useState("");
  const [baseBranch, setBaseBranch] = useState("main");
  const [headSha, setHeadSha] = useState("");
  const [mode, setMode] = useState<"standard" | "custom">("standard");
  const [customPrompt, setCustomPrompt] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repository.trim())) {
      setError("Repository must use the owner/repo format.");
      return;
    }
    if (!/^[0-9a-fA-F]{40}$/.test(headSha.trim())) {
      setError("Head SHA must be a full 40-character commit SHA.");
      return;
    }
    if (mode === "custom" && !customPrompt.trim()) {
      setError("Add custom review instructions for custom mode.");
      return;
    }

    const input: CreateReviewInput = {
      repository: repository.trim(),
      pr_number: Number(prNumber),
      base_branch: baseBranch.trim(),
      head_sha: headSha.trim(),
      mode,
      custom_prompt: mode === "custom" ? customPrompt.trim() : undefined,
    };
    setSubmitting(true);
    try {
      await api.createReview(input);
      await onCreated();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create review");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      title="Create a PR review"
      description="Queue a structured Qoder review. Findings will wait for human approval."
      onClose={onClose}
      wide
    >
      <form className="modal-form" onSubmit={submit}>
        <div className="form-grid">
          <label className="field field-span-2">
            <span>Repository</span>
            <input
              value={repository}
              onChange={(event) => setRepository(event.target.value)}
              placeholder="randcoo/ai-factory"
              autoFocus
              required
            />
          </label>
          <label className="field">
            <span>Pull request number</span>
            <input
              type="number"
              min="1"
              value={prNumber}
              onChange={(event) => setPrNumber(event.target.value)}
              placeholder="1"
              required
            />
          </label>
          <label className="field">
            <span>Base branch</span>
            <input
              value={baseBranch}
              onChange={(event) => setBaseBranch(event.target.value)}
              required
            />
          </label>
          <label className="field field-span-2">
            <span>Head commit SHA</span>
            <input
              value={headSha}
              onChange={(event) => setHeadSha(event.target.value)}
              placeholder="40-character commit SHA"
              required
            />
            <small>Required to publish inline comments on the reviewed diff.</small>
          </label>
          <label className="field field-span-2">
            <span>Review mode</span>
            <select
              value={mode}
              onChange={(event) =>
                setMode(event.target.value as "standard" | "custom")
              }
            >
              <option value="standard">Standard — correctness, security, tests</option>
              <option value="custom">Custom — add focused instructions</option>
            </select>
          </label>
          {mode === "custom" && (
            <label className="field field-span-2">
              <span>Custom instructions</span>
              <textarea
                rows={4}
                value={customPrompt}
                onChange={(event) => setCustomPrompt(event.target.value)}
                placeholder="Focus on authentication changes and migration safety."
                required
              />
            </label>
          )}
        </div>
        {error && <div className="form-error" role="alert">{error}</div>}
        <footer className="modal-actions">
          <button type="button" className="button button-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="button button-primary" disabled={submitting}>
            {submitting ? "Queueing…" : "Queue review"}
            {!submitting && <Icon name="plus" size={16} />}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
