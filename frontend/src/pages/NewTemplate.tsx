import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { ACCEPT, hasAllowedExtension } from "../types";

export default function NewTemplate() {
  const navigate = useNavigate();
  const fileRef = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError("Give the template a name to continue.");
      return;
    }
    if (!file) {
      setError("Choose a sample document to build the template from.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const created = await api.createTemplate(name.trim(), description, file);
      navigate(`/templates/${created.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  const isScan = file !== null && !file.name.toLowerCase().endsWith(".docx");

  return (
    <div className="page narrow">
      <div className="page-head">
        <h1>New template</h1>
      </div>

      <form onSubmit={submit} className="stack">
        <div className="fields">
          <label className="wide">
            Name
            <input autoFocus maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="wide">
            Description
            <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
        </div>

        <section>
          <h2>Sample document</h2>
          <div className="slots">
            <li>
              <span className={file ? "slot-file" : "muted"}>{file ? file.name : "No file chosen"}</span>
              <span className="slot-actions">
                <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => fileRef.current?.click()}>
                  {file ? "Change" : "Choose file"}
                </button>
                <input
                  ref={fileRef}
                  type="file"
                  hidden
                  accept={ACCEPT}
                  onChange={(e) => {
                    const picked = e.target.files?.[0];
                    if (picked) {
                      if (hasAllowedExtension(picked.name)) {
                        setFile(picked);
                        setError("");
                      } else setError(`"${picked.name}" is not a supported file. Use Word (.docx), PDF or an image.`);
                    }
                    e.target.value = "";
                  }}
                />
              </span>
            </li>
          </div>
          <p className="muted small">
            Best results come from a Word file: its layout is kept exactly. A PDF or a photo is read and rebuilt as a
            plain Word document, so its fonts and layout will differ from the original.
          </p>
        </section>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {busy && (
          <p className="muted">{isScan ? "Reading the document. A scan can take a minute or two…" : "Reading the document…"}</p>
        )}

        <div>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            Create template
          </button>
        </div>
      </form>
    </div>
  );
}
