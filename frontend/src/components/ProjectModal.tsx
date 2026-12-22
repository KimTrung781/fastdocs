import { X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { STATUSES, STATUS_LABEL, fmtDate, todayIso } from "../types";
import type { Project, Status, Tab } from "../types";
import DocumentsTab from "./DocumentsTab";
import ParametersTab from "./ParametersTab";

interface Props {
  id: number;
  initialTab?: Tab;
  onClose: () => void;
  onChanged: () => void;
}

const TABS: { id: Tab; label: string }[] = [
  { id: "details", label: "Details" },
  { id: "documents", label: "Documents" },
  { id: "parameters", label: "Parameters" },
];

export default function ProjectModal({ id, initialTab = "details", onClose, onChanged }: Props) {
  const [tab, setTab] = useState<Tab>(initialTab);
  const [project, setProject] = useState<Project | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    status: "started" as Status,
    started_at: "",
    ended_at: "",
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // The first load fills the form; later reloads must not overwrite what the person is typing.
  useEffect(() => {
    api
      .getProject(id)
      .then((p) => {
        setProject(p);
        setForm({
          name: p.name,
          description: p.description,
          status: p.status,
          started_at: p.started_at,
          ended_at: p.ended_at ?? "",
        });
      })
      .catch((e: Error) => setError(e.message));
  }, [id]);

  const reload = useCallback(() => {
    api
      .getProject(id)
      .then(setProject)
      .catch((e: Error) => setError(e.message));
  }, [id]);

  // While any document is being read, check back every couple of seconds.
  const scanning = project?.documents.some((d) => d.status === "queued" || d.status === "processing") ?? false;
  useEffect(() => {
    if (!scanning) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [scanning, reload]);

  // Tell the project list once scanning finishes, so its document counts stay right.
  useEffect(() => {
    if (project && !scanning) onChanged();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scanning]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const docsKey = project ? project.documents.map((d) => `${d.id}:${d.status}`).join(",") : "";
  const dirty =
    project !== null &&
    (form.name !== project.name ||
      form.description !== project.description ||
      form.status !== project.status ||
      form.started_at !== project.started_at ||
      form.ended_at !== (project.ended_at ?? ""));

  // The end date exists only while a project is ended: filled with today on ending, cleared otherwise.
  function changeStatus(status: Status) {
    setForm((f) => ({ ...f, status, ended_at: status === "ended" ? f.ended_at || todayIso() : "" }));
  }

  async function save() {
    if (!form.name.trim()) {
      setError("Give the project a name before saving.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const updated = await api.updateProject(id, {
        name: form.name.trim(),
        description: form.description,
        status: form.status,
        started_at: form.started_at || undefined,
        ended_at: form.status === "ended" ? form.ended_at || null : null,
      });
      setProject(updated);
      setForm((f) => ({ ...f, started_at: updated.started_at, ended_at: updated.ended_at ?? "" }));
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!project || !window.confirm(`Delete "${project.name}" and its documents? This can't be undone.`)) return;
    setBusy(true);
    try {
      await api.deleteProject(id);
      onChanged();
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const docsChanged = () => {
    reload();
    onChanged();
  };

  return (
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-title">
        <div className="dialog-head">
          <h2 id="dlg-title">{project ? project.name : "Project"}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        {project && (
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                className="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
              >
                {t.label}
              </button>
            ))}
          </div>
        )}

        {!project && !error && <p className="muted pad">Loading…</p>}
        {error && (
          <p className="error pad" role="alert">
            {error}
          </p>
        )}

        {project && (
          <div className="dialog-body" role="tabpanel">
            {tab === "details" && (
              <>
                <section className="fields fields-3">
                  <label className="wide">
                    Name
                    <input autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                  </label>
                  <label>
                    Status
                    <select value={form.status} onChange={(e) => changeStatus(e.target.value as Status)}>
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {STATUS_LABEL[s]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Day started
                    <input
                      type="date"
                      value={form.started_at}
                      onChange={(e) => setForm({ ...form, started_at: e.target.value })}
                    />
                  </label>
                  <label>
                    Day ended
                    <input
                      type="date"
                      value={form.ended_at}
                      min={form.started_at || undefined}
                      disabled={form.status !== "ended"}
                      onChange={(e) => setForm({ ...form, ended_at: e.target.value })}
                    />
                  </label>
                  <label className="wide">
                    Description
                    <textarea
                      rows={4}
                      value={form.description}
                      onChange={(e) => setForm({ ...form, description: e.target.value })}
                    />
                  </label>
                </section>
                <p className="muted small">
                  Created {fmtDate(project.created_at)}. Last changed {fmtDate(project.updated_at)}.
                </p>
              </>
            )}
            {tab === "documents" && <DocumentsTab project={project} onChanged={docsChanged} />}
            {tab === "parameters" && <ParametersTab project={project} refreshKey={docsKey} />}
          </div>
        )}

        {project && tab === "details" && (
          <div className="dialog-foot">
            <button className="btn btn-danger" onClick={remove} disabled={busy}>
              Delete project
            </button>
            <button className="btn btn-primary" onClick={save} disabled={busy || !dirty}>
              Save changes
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
