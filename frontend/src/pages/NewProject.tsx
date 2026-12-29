import { X } from "lucide-react";
import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import ServiceTypeField from "../components/ServiceTypeField";
import { ACCEPT, DOC_SLOTS, hasAllowedExtension, todayIso } from "../types";

interface PickerProps {
  slot: number;
  file: File | null;
  disabled: boolean;
  onChange: (file: File | null) => void;
  onReject: (message: string) => void;
}

function SlotPicker({ slot, file, disabled, onChange, onReject }: PickerProps) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <li>
      <span>Document {slot}</span>
      <span className={file ? "slot-file" : "muted"}>{file ? file.name : "Optional"}</span>
      <span className="slot-actions">
        <button type="button" className="btn btn-quiet" disabled={disabled} onClick={() => ref.current?.click()}>
          {file ? "Change" : "Choose file"}
        </button>
        {file && !disabled && (
          <button type="button" className="icon-btn" aria-label={`Remove file from document ${slot}`} onClick={() => onChange(null)}>
            <X size={16} />
          </button>
        )}
        <input
          ref={ref}
          type="file"
          hidden
          accept={ACCEPT}
          onChange={(e) => {
            const picked = e.target.files?.[0];
            if (picked) {
              if (hasAllowedExtension(picked.name)) onChange(picked);
              else onReject(`"${picked.name}" is not a supported file. Use PDF, Word (.docx) or an image.`);
            }
            e.target.value = "";
          }}
        />
      </span>
    </li>
  );
}

export default function NewProject() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [startedAt, setStartedAt] = useState(todayIso());
  const [serviceType, setServiceType] = useState("");
  const [files, setFiles] = useState<(File | null)[]>(Array(DOC_SLOTS).fill(null));
  const [createdId, setCreatedId] = useState<number | null>(null);
  const uploaded = useRef(new Set<number>()); // slots already sent, so a retry doesn't send them twice
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError("Give the project a name to continue.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      let id = createdId;
      if (id === null) {
        id = (await api.createProject({ name: name.trim(), description, started_at: startedAt || undefined, service_type: serviceType })).id;
        setCreatedId(id);
      }
      const todo = files.flatMap((file, i) => (file && !uploaded.current.has(i) ? [{ file, i }] : []));
      for (const [n, { file, i }] of todo.entries()) {
        setProgress(`Uploading ${file.name} (${n + 1} of ${todo.length})`);
        try {
          await api.uploadDocument(id, i + 1, file);
          uploaded.current.add(i);
        } catch (err) {
          throw new Error(`${file.name} could not be uploaded: ${(err as Error).message}`);
        }
      }
      navigate(`/projects?open=${id}&tab=${files.some(Boolean) ? "documents" : "details"}`);
    } catch (err) {
      setError((err as Error).message);
      setProgress("");
      setBusy(false);
    }
  }

  return (
    <div className="page narrow">
      <div className="page-head">
        <h1>New project</h1>
      </div>

      <form onSubmit={submit} className="stack">
        <div className="fields">
          <label className="wide">
            Name
            <input autoFocus maxLength={200} disabled={createdId !== null} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <ServiceTypeField disabled={createdId !== null} value={serviceType} onChange={setServiceType} />
          <label>
            Day started
            <input
              type="date"
              disabled={createdId !== null}
              value={startedAt}
              onChange={(e) => setStartedAt(e.target.value)}
            />
          </label>
          <label className="wide">
            Description
            <textarea
              rows={3}
              disabled={createdId !== null}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
        </div>

        <section>
          <h2>Documents</h2>
          <ul className="slots slots-pick">
            {files.slice(0, files.findLastIndex(Boolean) + 2).map((file, i) => (
              <SlotPicker
                key={i}
                slot={i + 1}
                file={file}
                disabled={busy}
                onChange={(f) => setFiles((cur) => cur.map((x, j) => (j === i ? f : x)))}
                onReject={setError}
              />
            ))}
          </ul>
          <p className="muted small">
            Up to {DOC_SLOTS} documents: PDF, Word (.docx) or images. WiWiPhotography reads each document and fills in the labelled details for you to
            review.
          </p>
        </section>

        {error && (
          <p className="error" role="alert">
            {error}{" "}
            {createdId !== null && (
              <>
                The project was created.{" "}
                <Link to={`/projects?open=${createdId}&tab=documents`}>Open it to add the document there</Link>, or
                fix the file and press Create again.
              </>
            )}
          </p>
        )}
        {progress && <p className="muted">{progress}</p>}

        <div>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {createdId !== null ? "Try again" : "Create project"}
          </button>
        </div>
      </form>
    </div>
  );
}
