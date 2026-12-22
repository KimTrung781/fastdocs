import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import type { Project, TemplateDetail } from "../types";

const norm = (s: string) => s.normalize("NFC").trim().toLowerCase();

export default function GenerateTab({ tpl }: { tpl: TemplateDetail }) {
  const [values, setValues] = useState<Record<number, string>>({});
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [note, setNote] = useState("");
  const [filename, setFilename] = useState(tpl.name);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");

  useEffect(() => {
    api.listProjects().then(setProjects).catch(() => setProjects([]));
  }, []);

  async function fillFrom(idText: string) {
    setProjectId(idText);
    setDone("");
    const project = projects.find((p) => String(p.id) === idText);
    if (!project) {
      setNote("");
      return;
    }
    try {
      const params = await api.listParams(project.id);
      const byName = new Map<string, string>();
      for (const p of params) if (p.value.trim() && !byName.has(norm(p.key))) byName.set(norm(p.key), p.value);
      const next = { ...values };
      let matched = 0;
      for (const f of tpl.fields) {
        const v = byName.get(norm(f.name));
        if (v !== undefined) {
          next[f.id] = v;
          matched++;
        }
      }
      setValues(next);
      setFilename(`${tpl.name} - ${project.name}`);
      setNote(
        `Filled ${matched} of ${tpl.fields.length} fields from "${project.name}". Fields whose names don't match a parameter are left for you.`
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function generate(e: FormEvent) {
    e.preventDefault();
    const empty = tpl.fields.filter((f) => !(values[f.id] ?? "").trim());
    if (
      empty.length > 0 &&
      !window.confirm(
        `${empty.length} ${empty.length === 1 ? "field is" : "fields are"} empty (${empty
          .slice(0, 3)
          .map((f) => f.name)
          .join(", ")}${empty.length > 3 ? ", …" : ""}) and will be left blank in the document. Generate anyway?`
      )
    )
      return;
    setBusy(true);
    setError("");
    setDone("");
    try {
      const payload: Record<string, string> = {};
      for (const f of tpl.fields) payload[String(f.id)] = values[f.id] ?? "";
      const blob = await api.generate(tpl.id, payload, filename);
      const name = filename.trim().toLowerCase().endsWith(".docx") ? filename.trim() : `${filename.trim() || tpl.name}.docx`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      setDone(`Created ${name}.`);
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
        <select value={projectId} onChange={(e) => fillFrom(e.target.value)}>
          <option value="">Don't fill automatically</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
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
                setDone("");
              }}
            />
          </label>
        ))}
      </div>

      <label>
        File name
        <input value={filename} onChange={(e) => setFilename(e.target.value)} />
      </label>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {done && <p className="ok">{done} It should be in your downloads.</p>}
      <div>
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? "Creating…" : "Create Word file"}
        </button>
      </div>
    </form>
  );
}
