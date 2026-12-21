import { useState } from "react";
import type { FormEvent } from "react";
import { Plus, Loader2 } from "lucide-react";
import { post } from "../api";
import type { Project } from "../types";
import { errorMessage } from "../utils";
import { Modal } from "../ui";

export function ProjectModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (project: Project) => void;
}) {
  const [name, setName] = useState("");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onCreated(await post<Project>("/projects", { name, question }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="A new research project" onClose={onClose}>
      <form className="modal-form" onSubmit={submit}>
        <p className="form-intro">
          Give your work a place to grow. You can refine the research question
          as the evidence develops.
        </p>
        <label>
          Project name
          <input
            autoFocus
            required
            minLength={2}
            maxLength={160}
            placeholder="e.g. Trustworthy retrieval systems"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Research question
          <textarea
            rows={4}
            maxLength={3000}
            placeholder="What do you want to understand?"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
        </label>
        {error && <div className="error-box">{error}</div>}
        <div className="modal-footer">
          <button className="button" type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="button primary" disabled={busy}>
            {busy ? <Loader2 size={16} className="spin" /> : <Plus size={16} />}
            Create project
          </button>
        </div>
      </form>
    </Modal>
  );
}
