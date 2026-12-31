import { X } from "lucide-react";
import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import DateField from "../components/DateField";
import FileDrop from "../components/FileDrop";
import ServiceTypeField from "../components/ServiceTypeField";
import { wrongDay } from "../dates";
import { useAskBeforeClosing, useAskBeforeLeaving, useStillHere } from "../hooks";
import { rich, tr } from "../i18n";
import { ACCEPT, DOC_SLOTS, refusal, todayIso } from "../types";

interface PickerProps {
  slot: number;
  file: File | null;
  disabled: boolean;
  onPick: (files: File[]) => void;
  onRemove: () => void;
}

function SlotPicker({ slot, file, disabled, onPick, onRemove }: PickerProps) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <li>
      <span>{tr("Document {slot}", { slot })}</span>
      <span className={file ? "slot-file" : "muted"}>{file ? file.name : tr("Optional")}</span>
      <span className="slot-actions">
        <button type="button" className="btn btn-quiet" disabled={disabled} onClick={() => ref.current?.click()}>
          {file ? tr("Change") : tr("Choose files")}
        </button>
        {file && !disabled && (
          <button type="button" className="icon-btn" aria-label={tr("Remove file from document {slot}", { slot })} onClick={onRemove}>
            <X size={16} />
          </button>
        )}
        <input
          ref={ref}
          type="file"
          hidden
          multiple
          accept={ACCEPT}
          onChange={(e) => {
            const picked = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (picked.length > 0) onPick(picked);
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
  const stillHere = useStillHere();
  const started = name.trim() !== "" || description.trim() !== "" || files.some(Boolean);
  useAskBeforeLeaving(started && createdId === null && !busy, tr("Leave without creating this project?"));
  useAskBeforeClosing(busy); // another page can be opened meanwhile, but closing the window would stop the uploads

  /** The first picked file goes to place `at` (instead of the file that is there), the others to the empty places. */
  function place(picked: File[], at: number) {
    const problems = picked.map((f) => refusal(f.name)).filter(Boolean);
    const next = [...files];
    let free = at;
    for (const file of picked.filter((f) => !refusal(f.name))) {
      if (free === -1) {
        problems.push(tr("A project holds {max} documents, so there was no room for {files}.", { max: DOC_SLOTS, files: `"${file.name}"` }));
        continue;
      }
      next[free] = file;
      free = next.indexOf(null);
    }
    setFiles(next);
    setError(problems.join("\n"));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError(tr("Give the project a name to continue."));
      return;
    }
    const wrong = wrongDay({ [tr("Day started")]: startedAt });
    if (wrong) {
      setError(wrong);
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
        setProgress(tr("Adding {file} ({n} of {all})…", { file: file.name, n: n + 1, all: todo.length }));
        try {
          await api.uploadDocument(id, i + 1, file);
          uploaded.current.add(i);
        } catch (err) {
          throw new Error(tr('"{file}" was not added: {why}', { file: file.name, why: (err as Error).message }));
        }
      }
      if (stillHere.current) navigate(`/projects?open=${id}&tab=${files.some(Boolean) ? "documents" : "details"}`);
    } catch (err) {
      setError((err as Error).message);
      setProgress("");
      setBusy(false);
    }
  }

  return (
    <div className="page narrow">
      <div className="page-head">
        <h1>{tr("New project")}</h1>
      </div>

      <form onSubmit={submit} className="stack">
        <div className="fields">
          <label className="wide">
            {tr("Name")}
            <input autoFocus maxLength={200} disabled={createdId !== null} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <ServiceTypeField disabled={createdId !== null} value={serviceType} onChange={setServiceType} />
          <label>
            {tr("Day started")}
            <DateField disabled={createdId !== null} value={startedAt} onChange={setStartedAt} />
          </label>
          <label className="wide">
            {tr("Description")}
            <textarea
              rows={3}
              disabled={createdId !== null}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
        </div>

        <section>
          <h2>{tr("Documents")}</h2>
          <FileDrop disabled={busy} onFiles={(dropped) => place(dropped, files.indexOf(null))}>
            <ul className="slots slots-pick">
              {files.slice(0, files.findLastIndex(Boolean) + 2).map((file, i) => (
                <SlotPicker
                  key={i}
                  slot={i + 1}
                  file={file}
                  disabled={busy}
                  onPick={(picked) => place(picked, i)}
                  onRemove={() => setFiles((cur) => cur.map((x, j) => (j === i ? null : x)))}
                />
              ))}
            </ul>
            <p className="muted small">
              {tr("Up to {max} documents: PDF, Word (.docx) or pictures. Choose several at once, or drop them here. WiWiPhotography reads each document and fills in the labelled details for you to review.", {
                max: DOC_SLOTS,
              })}
            </p>
          </FileDrop>
        </section>

        {error && (
          <p className="error lines" role="alert">
            {error}{" "}
            {createdId !== null && (
              <>
                {rich('The project was created. {open}, or fix the file and press "Try again".', {
                  open: <Link to={`/projects?open=${createdId}&tab=documents`}>{tr("Open it to add the document there")}</Link>,
                })}
              </>
            )}
          </p>
        )}
        {progress && <p className="muted">{progress}</p>}

        <div>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {createdId !== null ? tr("Try again") : tr("Create project")}
          </button>
        </div>
      </form>
    </div>
  );
}
