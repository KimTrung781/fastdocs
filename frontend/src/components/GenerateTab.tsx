import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import { fmtDay } from "../types";
import type { Project, TemplateDetail } from "../types";
import { ask } from "../ask";
import { readyText } from "../desktop";
import { useAskBeforeLeaving } from "../hooks";

const norm = (s: string) => s.normalize("NFC").trim().toLowerCase();

export default function GenerateTab({ tpl }: { tpl: TemplateDetail }) {
  const [values, setValues] = useState<Record<number, string>>({});
  const [filled, setFilled] = useState<Record<number, string>>({}); // what came from the chosen project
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
  useAskBeforeLeaving(typed, "Leave without creating the document? What you typed here will be gone.");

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
    try {
      const params = chosen ? await api.listParams(chosen.id) : [];
      if (choice !== lastChoice.current) return; // another project was chosen in the meantime
      const byName = new Map<string, string>();
      for (const p of params) if (p.value.trim() && !byName.has(norm(p.key))) byName.set(norm(p.key), p.value);
      const fresh: Record<number, string> = {};
      for (const f of tpl.fields) {
        const v = byName.get(norm(f.name));
        if (v !== undefined) fresh[f.id] = v;
      }
      // What came from the previous project goes, or one customer's ID number would end up in another one's contract.
      // What was typed by hand stays, unless this project has a value for it.
      setValues((now) => ({ ...Object.fromEntries(Object.entries(now).filter(([id, v]) => v !== filled[Number(id)])), ...fresh }));
      setFilled(fresh);
      if (chosen) {
        setNote(
          `Filled ${Object.keys(fresh).length} of ${tpl.fields.length} fields from "${chosen.name}". Fields whose names don't match a parameter are left for you.`,
        );
      }
    } catch (e) {
      if (choice === lastChoice.current) setError((e as Error).message);
    }
  }

  async function generate(e: FormEvent) {
    e.preventDefault();
    const empty = tpl.fields.filter((f) => !(values[f.id] ?? "").trim());
    if (
      empty.length > 0 &&
      !(await ask(
        `${empty.length} ${empty.length === 1 ? "field is" : "fields are"} empty (${empty
          .slice(0, 3)
          .map((f) => f.name)
          .join(", ")}${empty.length > 3 ? ", …" : ""}) and will be left blank in the document. Generate anyway?`,
        "Generate anyway",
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
    return <p className="muted">This template has no fields yet. Add some on the Fields tab, then come back to fill them in.</p>;

  return (
    <form className="gen stack" onSubmit={generate}>
      <label>
        Fill from a project
        <select value={project ? String(project.id) : ""} onChange={(e) => void fillFrom(e.target.value)}>
          <option value="">Don't fill automatically</option>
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
          </label>
        ))}
      </div>

      <label>
        File name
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
          {busy ? "Creating…" : "Create Word file"}
        </button>
      </div>
    </form>
  );
}
