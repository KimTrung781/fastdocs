import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import FileDrop from "../components/FileDrop";
import { useAskBeforeClosing, useAskBeforeLeaving, useStillHere } from "../hooks";
import { tr } from "../i18n";
import { ACCEPT, refusal } from "../types";

export default function NewTemplate() {
  const navigate = useNavigate();
  const fileRef = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const stillHere = useStillHere();
  useAskBeforeLeaving(!busy && (name.trim() !== "" || file !== null), tr("Leave without creating this template?"));
  useAskBeforeClosing(busy); // another page can be opened meanwhile, but closing the window would stop the reading

  function choose(picked: File | undefined) {
    if (!picked) return;
    const problem = refusal(picked.name);
    if (!problem) setFile(picked);
    setError(problem);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError(tr("Give the template a name to continue."));
      return;
    }
    if (!file) {
      setError(tr("Choose a sample document to build the template from."));
      return;
    }
    setBusy(true);
    setError("");
    try {
      const created = await api.createTemplate(name.trim(), description, file);
      if (stillHere.current) navigate(`/templates/${created.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const isScan = file !== null && !file.name.toLowerCase().endsWith(".docx");

  return (
    <div className="page narrow">
      <div className="page-head">
        <h1>{tr("New template")}</h1>
      </div>

      <form onSubmit={submit} className="stack">
        <div className="fields">
          <label className="wide">
            {tr("Name")}
            <input autoFocus maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="wide">
            {tr("Description")}
            <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
        </div>

        <section>
          <h2>{tr("Sample document")}</h2>
          <FileDrop disabled={busy} onFiles={(files) => choose(files[0])}>
            <ul className="slots">
              <li>
                <span className={file ? "slot-file" : "muted"}>{file ? file.name : tr("No file chosen")}</span>
                <span className="slot-actions">
                  <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => fileRef.current?.click()}>
                    {file ? tr("Change") : tr("Choose file")}
                  </button>
                  <input
                    ref={fileRef}
                    type="file"
                    hidden
                    accept={ACCEPT}
                    onChange={(e) => {
                      choose(e.target.files?.[0]);
                      e.target.value = "";
                    }}
                  />
                </span>
              </li>
            </ul>
          </FileDrop>
          <p className="muted small">
            {tr("Best results come from a Word file: its layout is kept exactly. A PDF or a photo is read and rebuilt as a plain Word document, so its fonts and layout will differ from the original.")}
          </p>
        </section>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {busy && (
          <p className="muted">
            {isScan
              ? tr("Reading the document. A scan can take a minute or two. You can go on with something else: the template will be in the list when it is ready.")
              : tr("Reading the document…")}
          </p>
        )}

        <div>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {tr("Create template")}
          </button>
        </div>
      </form>
    </div>
  );
}
