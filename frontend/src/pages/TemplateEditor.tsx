import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import FieldsTab from "../components/FieldsTab";
import GenerateTab from "../components/GenerateTab";
import { tr } from "../i18n";
import { sourceLabel } from "../types";
import type { TemplateDetail } from "../types";
import { ask } from "../ask";

type TabId = "fields" | "generate";

export default function TemplateEditor() {
  const { id } = useParams();
  const tid = Number(id);
  const navigate = useNavigate();
  const [tpl, setTpl] = useState<TemplateDetail | null>(null);
  const [name, setName] = useState("");
  const [tab, setTab] = useState<TabId>("fields");
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .getTemplate(tid)
      .then((t) => {
        setTpl(t);
        setName(t.name);
      })
      .catch((e: Error) => setError(e.message));
  }, [tid]);

  async function rename() {
    if (!tpl || name.trim() === tpl.name) return;
    if (!name.trim()) {
      setName(tpl.name);
      return;
    }
    try {
      setTpl(await api.updateTemplate(tid, { name: name.trim() }));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove() {
    if (!tpl || !(await ask(tr('Delete the template "{name}"? This can\'t be undone.', { name: tpl.name }), tr("Delete template")))) return;
    try {
      await api.deleteTemplate(tid);
      navigate("/templates");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (error && !tpl)
    return (
      <div className="page">
        <p className="error" role="alert">
          {error}
        </p>
        <Link to="/templates">{tr("Back to templates")}</Link>
      </div>
    );
  if (!tpl) return <p className="muted">{tr("Loading…")}</p>;

  return (
    <div className="page wide">
      <div className="page-head">
        <div className="title-block">
          <Link className="crumb" to="/templates">
            {tr("Templates")}
          </Link>
          <input
            className="title-input"
            aria-label={tr("Template name")}
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
            onBlur={rename}
          />
          <span className="muted small">{tr("Made from {kind}: {file}", { kind: sourceLabel(tpl.source_kind), file: tpl.source_name })}</span>
        </div>
        <button className="btn btn-danger" onClick={remove}>
          {tr("Delete template")}
        </button>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="tabs tabs-flush" role="tablist">
        {(
          [
            ["fields", tr("Fields")],
            ["generate", tr("Create a document")],
          ] as [TabId, string][]
        ).map(([tabId, label]) => (
          <button key={tabId} role="tab" className="tab" aria-selected={tab === tabId} onClick={() => setTab(tabId)}>
            {label}
          </button>
        ))}
      </div>

      {/* both are kept, so that a look at the other tab does not empty the form */}
      <div className="tab-body" role="tabpanel" hidden={tab !== "fields"}>
        <FieldsTab tpl={tpl} onChange={setTpl} />
      </div>
      <div className="tab-body" role="tabpanel" hidden={tab !== "generate"}>
        <GenerateTab tpl={tpl} />
      </div>
    </div>
  );
}
