import { useEffect, useRef, useState } from "react";
import { api, documentFileUrl } from "../api";
import { DOC_SLOTS, ACCEPT, hasAllowedExtension } from "../types";
import type { Doc, Project } from "../types";
import { DocStatusPill } from "./StatusPill";
import { ask } from "../ask";

interface RowProps {
  slot: number;
  doc: Doc | undefined;
  projectId: number;
  onChanged: () => void;
  onError: (message: string) => void;
}

function SlotRow({ slot, doc, projectId, onChanged, onError }: RowProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState(doc?.title ?? "");
  const [type, setType] = useState(doc?.doc_type ?? "");
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    setTitle(doc?.title ?? "");
    setType(doc?.doc_type ?? "");
  }, [doc?.id, doc?.title, doc?.doc_type]);

  const scanning = doc?.status === "queued" || doc?.status === "processing";

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    onError("");
    try {
      await action();
      onChanged();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function pick(file: File) {
    if (!hasAllowedExtension(file.name)) {
      onError(`"${file.name}" is not a supported file. Use PDF, Word (.docx) or an image.`);
      return;
    }
    if (doc && !(await ask(`Replace "${doc.file_name}"? Its scanned parameters will be removed.`, "Replace"))) return;
    run(() => api.uploadDocument(projectId, slot, file, type));
  }

  function saveField(field: "title" | "doc_type", value: string, current: string) {
    if (!doc || value.trim() === current) return;
    run(() => api.updateDocument(doc.id, { [field]: value }));
  }

  async function toggleText() {
    if (text !== null) {
      setText(null);
      return;
    }
    if (!doc) return;
    try {
      setText((await api.documentText(doc.id)).text || "(nothing was read from this document)");
    } catch (e) {
      onError((e as Error).message);
    }
  }

  const picker = (
    <input
      ref={fileRef}
      type="file"
      hidden
      accept={ACCEPT}
      onChange={(e) => {
        const file = e.target.files?.[0];
        if (file) void pick(file);
        e.target.value = "";
      }}
    />
  );

  if (!doc) {
    return (
      <li className="doc">
        <div className="doc-head">
          <strong>Document {slot}</strong>
          <button className="btn btn-quiet" disabled={busy} onClick={() => fileRef.current?.click()}>
            Add document
          </button>
        </div>
        <span className="muted">Empty. Add a PDF, a Word file or a photo.</span>
        {picker}
      </li>
    );
  }

  return (
    <li className="doc">
      <div className="doc-head">
        <strong>Document {slot}</strong>
        <DocStatusPill status={doc.status} />
      </div>

      <div className="doc-fields">
        <label>
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} onBlur={() => saveField("title", title, doc.title)} />
        </label>
        <label>
          Type
          <input
            placeholder="e.g. Contract"
            value={type}
            onChange={(e) => setType(e.target.value)}
            onBlur={() => saveField("doc_type", type, doc.doc_type)}
          />
        </label>
      </div>

      <span className="muted small">
        {doc.file_name}
        {doc.status === "done" &&
          ` (${doc.engine === "ocr" ? "scanned" : "read directly"}, ${doc.page_count} ${doc.page_count === 1 ? "page" : "pages"})`}
      </span>
      {doc.status === "failed" && (
        <p className="error small" role="alert">
          {doc.error}
        </p>
      )}

      <div className="doc-actions">
        <a className="btn btn-quiet" href={documentFileUrl(doc.id)} target="_blank" rel="noreferrer">
          Open original
        </a>
        <button className="btn btn-quiet" disabled={busy || scanning} onClick={() => run(() => api.rescanDocument(doc.id))}>
          Scan again
        </button>
        <button className="btn btn-quiet" disabled={busy} onClick={() => fileRef.current?.click()}>
          Replace file
        </button>
        {doc.status === "done" && (
          <button className="btn btn-quiet" onClick={toggleText}>
            {text === null ? "Show extracted text" : "Hide extracted text"}
          </button>
        )}
        <button
          className="btn btn-danger"
          disabled={busy}
          onClick={async () => {
            if (await ask(`Remove "${doc.file_name}" and its parameters?`, "Remove")) run(() => api.deleteDocument(doc.id));
          }}
        >
          Remove
        </button>
      </div>
      {text !== null && <pre className="extracted">{text}</pre>}
      {picker}
    </li>
  );
}

export default function DocumentsTab({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const [error, setError] = useState("");
  const used = new Set(project.documents.map((d) => d.slot));
  const slots = Array.from({ length: DOC_SLOTS }, (_, i) => i + 1);
  const nextFree = slots.find((s) => !used.has(s)); // only one empty place is offered at a time
  return (
    <div>
      <p className="muted small">
        {used.size} of {DOC_SLOTS} documents
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <ul className="doc-list">
        {slots.filter((s) => used.has(s) || s === nextFree).map((slot) => (
          <SlotRow
            key={slot}
            slot={slot}
            doc={project.documents.find((d) => d.slot === slot)}
            projectId={project.id}
            onChanged={onChanged}
            onError={setError}
          />
        ))}
      </ul>
    </div>
  );
}
