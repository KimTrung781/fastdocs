import { useEffect, useRef, useState } from "react";
import { api, documentFileUrl } from "../api";
import { DOC_SLOTS, ACCEPT, refusal } from "../types";
import type { Doc, Project } from "../types";
import FileDrop from "./FileDrop";
import { DocStatusPill } from "./StatusPill";
import { ask } from "../ask";
import { tr } from "../i18n";

interface RowProps {
  slot: number;
  doc: Doc | undefined;
  projectId: number;
  adding: boolean;
  onAdd: (files: File[]) => void;
  onChanged: () => void;
  onError: (message: string) => void;
}

function SlotRow({ slot, doc, projectId, adding, onAdd, onChanged, onError }: RowProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState(doc?.title ?? "");
  const [type, setType] = useState(doc?.doc_type ?? "");
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    setTitle(doc?.title ?? "");
    setType(doc?.doc_type ?? "");
  }, [doc?.id, doc?.title, doc?.doc_type]);
  useEffect(() => setText(null), [doc?.id, doc?.status]); // the text of another file, or from before "Scan again"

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

  async function replace(file: File) {
    const problem = refusal(file.name);
    if (problem) {
      onError(problem);
      return;
    }
    if (doc && !(await ask(tr('Replace "{file}"? Its scanned parameters will be removed.', { file: doc.file_name }), tr("Replace")))) return;
    run(() => api.uploadDocument(projectId, slot, file, type));
  }

  // Without "busy": these run when a box is left, and a button that was just being pressed must not switch off.
  function saveField(field: "title" | "doc_type", value: string, current: string) {
    if (!doc || value.trim() === current) return;
    onError("");
    api
      .updateDocument(doc.id, { [field]: value })
      .then(onChanged)
      .catch((e: Error) => onError(e.message));
  }

  async function toggleText() {
    if (text !== null) {
      setText(null);
      return;
    }
    if (!doc) return;
    try {
      setText((await api.documentText(doc.id)).text || tr("(nothing was read from this document)"));
    } catch (e) {
      onError((e as Error).message);
    }
  }

  const picker = (
    <input
      ref={fileRef}
      type="file"
      hidden
      multiple={!doc}
      accept={ACCEPT}
      onChange={(e) => {
        const files = Array.from(e.target.files ?? []);
        e.target.value = "";
        if (files.length === 0) return;
        if (doc) void replace(files[0]);
        else onAdd(files);
      }}
    />
  );

  if (!doc) {
    return (
      <li className="doc">
        <div className="doc-head">
          <strong>{tr("Document {slot}", { slot })}</strong>
          <button className="btn btn-quiet" disabled={adding} onClick={() => fileRef.current?.click()}>
            {tr("Add documents")}
          </button>
        </div>
        <span className="muted">{tr("Empty. Add PDFs, Word files or photos, several at once if you like, or drop them here.")}</span>
        {picker}
      </li>
    );
  }

  return (
    <li className="doc">
      <div className="doc-head">
        <strong>{tr("Document {slot}", { slot })}</strong>
        <DocStatusPill status={doc.status} />
      </div>

      <div className="doc-fields">
        <label>
          {tr("Title")}
          <input maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} onBlur={() => saveField("title", title, doc.title)} />
        </label>
        <label>
          {tr("Type")}
          <input
            maxLength={80}
            placeholder={tr("e.g. Contract")}
            value={type}
            onChange={(e) => setType(e.target.value)}
            onBlur={() => saveField("doc_type", type, doc.doc_type)}
          />
        </label>
      </div>

      <span className="muted small">
        {doc.file_name}
        {doc.status === "done" &&
          ` (${doc.engine === "ocr" ? tr("scanned") : tr("read directly")}, ${doc.page_count === 1 ? tr("1 page") : tr("{n} pages", { n: doc.page_count })})`}
      </span>
      {doc.status === "failed" && (
        <p className="error small" role="alert">
          {doc.error}
        </p>
      )}

      <div className="doc-actions">
        <a className="btn btn-quiet" href={documentFileUrl(doc.id)} target="_blank" rel="noreferrer">
          {tr("Open original")}
        </a>
        <button className="btn btn-quiet" disabled={busy || scanning} onClick={() => run(() => api.rescanDocument(doc.id))}>
          {tr("Scan again")}
        </button>
        <button className="btn btn-quiet" disabled={busy} onClick={() => fileRef.current?.click()}>
          {tr("Replace file")}
        </button>
        {doc.status === "done" && (
          <button className="btn btn-quiet" onClick={toggleText}>
            {text === null ? tr("Show extracted text") : tr("Hide extracted text")}
          </button>
        )}
        <button
          className="btn btn-danger"
          disabled={busy}
          onClick={async () => {
            if (await ask(tr('Remove "{file}" and its parameters?', { file: doc.file_name }), tr("Remove"))) run(() => api.deleteDocument(doc.id));
          }}
        >
          {tr("Remove")}
        </button>
      </div>
      {text !== null && <pre className="extracted">{text}</pre>}
      {picker}
    </li>
  );
}

export default function DocumentsTab({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const [error, setError] = useState("");
  const [adding, setAdding] = useState("");
  const used = new Set(project.documents.map((d) => d.slot));
  const slots = Array.from({ length: DOC_SLOTS }, (_, i) => i + 1);
  const free = slots.filter((s) => !used.has(s));

  /** Put the files in the free places, one after the other. */
  async function add(files: File[]) {
    if (adding) return;
    setError("");
    const problems = files.map((f) => refusal(f.name)).filter(Boolean);
    const good = files.filter((f) => !refusal(f.name));
    if (good.length > free.length) {
      const left = good.splice(free.length).map((f) => `"${f.name}"`);
      problems.push(tr("A project holds {max} documents, so there was no room for {files}.", { max: DOC_SLOTS, files: left.join(", ") }));
    }
    for (const [n, file] of good.entries()) {
      setAdding(good.length > 1 ? tr("Adding {file} ({n} of {all})…", { file: file.name, n: n + 1, all: good.length }) : tr("Adding {file}…", { file: file.name }));
      try {
        await api.uploadDocument(project.id, free[n], file);
      } catch (e) {
        problems.push(tr('"{file}" was not added: {why}', { file: file.name, why: (e as Error).message }));
      }
      onChanged();
    }
    setAdding("");
    setError(problems.join("\n"));
  }

  return (
    <FileDrop disabled={!!adding} onFiles={(files) => void add(files)}>
      <p className="muted small">
        {tr("{n} of {max} documents", { n: used.size, max: DOC_SLOTS })}
      </p>
      {error && (
        <p className="error lines" role="alert">
          {error}
        </p>
      )}
      {adding && (
        <p className="muted" role="status">
          {adding}
        </p>
      )}
      <ul className="doc-list">
        {/* only one empty place is offered at a time */}
        {slots.filter((s) => used.has(s) || s === free[0]).map((slot) => (
          <SlotRow
            key={slot}
            slot={slot}
            doc={project.documents.find((d) => d.slot === slot)}
            projectId={project.id}
            adding={!!adding}
            onAdd={(files) => void add(files)}
            onChanged={onChanged}
            onError={setError}
          />
        ))}
      </ul>
    </FileDrop>
  );
}
