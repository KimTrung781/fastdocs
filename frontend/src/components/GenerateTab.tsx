import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import { fmtDay } from "../types";
import type { FilledField, Project, TemplateDetail } from "../types";
import { ask } from "../ask";
import { readyText } from "../desktop";
import { useAskBeforeLeaving } from "../hooks";
import { tr } from "../i18n";

export default function GenerateTab({ tpl }: { tpl: TemplateDetail }) {
  const [values, setValues] = useState<Record<number, string>>({});
  const [filled, setFilled] = useState<Record<number, FilledField>>({}); // what came from the chosen project
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [note, setNote] = useState("");
  const [ownName, setOwnName] = useState<string | null>(null); // null: the suggested file name is used
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const [typed, setTyped] = useState(false); // something was entered by hand since the last document
  const lastChoice = useRef(0);

  const filename = ownName ?? (project ? `${tpl.name} - ${project.name}` : tpl.name);
  useAskBeforeLeaving(typed, tr("Leave without creating the document? What you typed here will be gone."));

  useEffect(() => {
    api.listProjects("", undefined, "started").then(setProjects).catch(() => setProjects([]));
  }, []);

  async function fillFrom(idText: string) {
    const choice = ++lastChoice.current;
    const chosen = projects.find((p) => String(p.id) === idText) ?? null;
    setProject(chosen);
    setOwnName(null);
    setDone("");
    setError("");
    setNote("");
    let found: FilledField[] = [];
    let problem = "";
    try {
      if (chosen) found = await api.fillFromProject(tpl.id, chosen.id);
    } catch (e) {
      problem = (e as Error).message;
    }
    if (choice !== lastChoice.current) return; // another project was chosen in the meantime
    // What came from the previous project goes, or one customer's ID number would end up in another one's contract.
    // What was typed by hand stays, unless this project has a value for it.
    setValues((now) => ({
      ...Object.fromEntries(Object.entries(now).filter(([id, v]) => v !== filled[Number(id)]?.value)),
      ...Object.fromEntries(found.map((f) => [f.field_id, f.value])),
    }));
    setFilled(Object.fromEntries(found.map((f) => [f.field_id, f])));
    setError(problem);
    if (chosen && !problem) {
      setNote(
        tr('{n} of {all} fields were filled in from "{project}". Check them, and fill in the others yourself.', {
          n: found.length,
          all: tpl.fields.length,
          project: chosen.name,
        }),
      );
    }
  }

  async function generate(e: FormEvent) {
    e.preventDefault();
    const empty = tpl.fields.filter((f) => !(values[f.id] ?? "").trim());
    if (
      empty.length > 0 &&
      !(await ask(
        tr("These fields are empty and will be blank in the document: {names}. Create it anyway?", {
          names: empty
            .slice(0, 5)
            .map((f) => f.name)
            .concat(empty.length > 5 ? "…" : [])
            .join(", "),
        }),
        tr("Create it anyway"),
      ))
    )
      return;
    setBusy(true);
    setError("");
    setDone("");
    try {
      const payload: Record<string, string> = {};
      for (const f of tpl.fields) payload[String(f.id)] = values[f.id] ?? "";
      const name = await api.downloadGenerated(tpl.id, payload, filename);
      setDone(readyText(name));
      setTyped(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (tpl.fields.length === 0)
    return <p className="muted">{tr("This template has no fields yet. Add some on the Fields tab, then come back to fill them in.")}</p>;

  return (
    <form className="gen stack" onSubmit={generate}>
      <label>
        {tr("Fill from a project")}
        <select value={project ? String(project.id) : ""} onChange={(e) => void fillFrom(e.target.value)}>
          <option value="">{tr("Don't fill automatically")}</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({fmtDay(p.started_at)})
            </option>
          ))}
        </select>
      </label>
      {note && <p className="muted small">{note}</p>}

      <div className="gen-fields">
        {tpl.fields.map((f) => (
          <label key={f.id}>
            {f.name}
            <textarea
              className="autosize"
              rows={1}
              placeholder={f.sample_value}
              value={values[f.id] ?? ""}
              onChange={(e) => {
                setValues({ ...values, [f.id]: e.target.value });
                setTyped(true);
                setDone("");
              }}
            />
            {filled[f.id] && filled[f.id].value === values[f.id] && (
              <small className="field-auto">
                {filled[f.id].detail ? tr("From the project: {detail}", { detail: filled[f.id].detail }) : tr("From the project's parameters")}
              </small>
            )}
          </label>
        ))}
      </div>

      <label>
        {tr("File name")}
        <input maxLength={120} value={filename} onChange={(e) => setOwnName(e.target.value)} />
      </label>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {done && <p className="ok">{done}</p>}
      <div>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? tr("Creating…") : tr("Create Word file")}
        </button>
      </div>
    </form>
  );
}
