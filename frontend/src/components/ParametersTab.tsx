import { Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api";
import { LOW_CONFIDENCE } from "../types";
import type { Param, Project } from "../types";
import { ask } from "../ask";
import { useAskBeforeClosing } from "../hooks";
import { tr } from "../i18n";

interface RowProps {
  param: Param;
  onSaved: (p: Param) => void;
  onDeleted: (id: number) => void;
  onError: (message: string) => void;
}

function ParamRow({ param, onSaved, onDeleted, onError }: RowProps) {
  const [key, setKey] = useState(param.key);
  const [value, setValue] = useState(param.value);

  useEffect(() => {
    setKey(param.key);
    setValue(param.value);
  }, [param.key, param.value]);

  useAskBeforeClosing(key !== param.key || value !== param.value);

  const unsure =
    param.origin === "scan" && !param.edited && param.confidence !== null && param.confidence < LOW_CONFIDENCE;

  async function save() {
    const name = key.trim() ? key : param.key; // a parameter needs a name
    if (name !== key) setKey(name);
    if (name === param.key && value === param.value) return;
    try {
      onError("");
      onSaved(await api.updateParam(param.id, { key: name, value }));
    } catch (e) {
      onError((e as Error).message);
    }
  }

  async function remove() {
    // what the scanner found comes back with "Scan again"; what was typed by hand does not
    if ((param.origin === "manual" || param.edited) && !(await ask(tr('Delete "{name}"? You typed this one, so it can\'t be found again by scanning.', { name: param.key }), tr("Delete")))) return;
    try {
      await api.deleteParam(param.id);
      onDeleted(param.id);
    } catch (e) {
      onError((e as Error).message);
    }
  }

  return (
    <li className="param-row">
      <input
        aria-label={tr("Parameter name")}
        maxLength={120}
        value={key}
        onChange={(e) => setKey(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        onBlur={save}
      />
      <textarea
        aria-label={tr("Value of {name}", { name: param.key })}
        className="autosize"
        rows={1}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={save}
      />
      <span className="param-side">
        {unsure && (
          <span className="check" title={tr("The scanner was not sure about this one. Compare it with the original.")}>
            {tr("Check")}
          </span>
        )}
        <button className="icon-btn" aria-label={tr("Delete {name}", { name: param.key })} onClick={remove}>
          <Trash2 size={16} />
        </button>
      </span>
    </li>
  );
}

interface Props {
  project: Project;
  refreshKey: string; // changes whenever a document finishes scanning
}

export default function ParametersTab({ project, refreshKey }: Props) {
  const [params, setParams] = useState<Param[] | null>(null);
  const [error, setError] = useState("");
  const [newDoc, setNewDoc] = useState("");
  const [newKey, setNewKey] = useState("");
  const [newValue, setNewValue] = useState("");
  const [adding, setAdding] = useState(false);
  useAskBeforeClosing(newKey.trim() !== "" || newValue.trim() !== "");

  const load = useCallback(() => {
    api
      .listParams(project.id)
      .then(setParams)
      .catch((e: Error) => setError(e.message));
  }, [project.id]);

  useEffect(load, [load, refreshKey]);

  const replace = (p: Param) => setParams((cur) => cur && cur.map((x) => (x.id === p.id ? p : x)));
  const drop = (id: number) => setParams((cur) => cur && cur.filter((x) => x.id !== id));

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!newKey.trim()) {
      setError(tr("Give the parameter a name."));
      return;
    }
    if (adding) return; // Enter pressed twice
    setAdding(true);
    try {
      setError("");
      const created = await api.createParam(project.id, {
        key: newKey,
        value: newValue,
        document_id: newDoc ? Number(newDoc) : null,
      });
      setParams((cur) => (cur ? [...cur, created] : [created]));
      setNewKey("");
      setNewValue("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setAdding(false);
    }
  }

  const scanning = project.documents.some((d) => d.status === "queued" || d.status === "processing");
  const groups = [
    ...project.documents.map((d) => ({
      id: d.id as number | null,
      title: `${tr("Document {slot}", { slot: d.slot })}: ${d.title || d.file_name}`,
      items: (params ?? []).filter((p) => p.document_id === d.id),
      doc: d,
    })),
    { id: null, title: tr("Added by you"), items: (params ?? []).filter((p) => p.document_id === null), doc: undefined },
  ].filter((g) => g.items.length > 0 || g.doc !== undefined);

  return (
    <div>
      <form className="add-param" onSubmit={add}>
        <select aria-label={tr("Belongs to")} value={newDoc} onChange={(e) => setNewDoc(e.target.value)}>
          <option value="">{tr("General")}</option>
          {project.documents.map((d) => (
            <option key={d.id} value={d.id}>
              {tr("Document {slot}", { slot: d.slot })}
            </option>
          ))}
        </select>
        <input aria-label={tr("New parameter name")} maxLength={120} placeholder={tr("Name")} value={newKey} onChange={(e) => setNewKey(e.target.value)} />
        <input aria-label={tr("New parameter value")} placeholder={tr("Value")} value={newValue} onChange={(e) => setNewValue(e.target.value)} />
        <button className="btn btn-quiet" type="submit">
          {tr("Add parameter")}
        </button>
      </form>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!params && !error && <p className="muted">{tr("Loading…")}</p>}
      {scanning && <p className="muted">{tr("Reading your documents. New parameters appear here as soon as they are ready.")}</p>}

      {params && params.length === 0 && !scanning && (
        <p className="muted">
          {tr("No parameters yet. Add a document on the Documents tab, or add one by hand above. Parameters are found in lines written like \"Label: value\".")}
        </p>
      )}

      {groups.map((g) => (
        <section className="param-group" key={g.id ?? "manual"}>
          <h3>{g.title}</h3>
          {g.items.length === 0 ? (
            <p className="muted small">
              {g.doc && (g.doc.status === "queued" || g.doc.status === "processing")
                ? tr("Reading…")
                : g.doc?.status === "failed"
                  ? tr("This document could not be read.")
                  : tr("Nothing in this document looked like a labelled field.")}
            </p>
          ) : (
            <ul className="param-list">
              {g.items.map((p) => (
                <ParamRow key={p.id} param={p} onSaved={replace} onDeleted={drop} onError={setError} />
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}
