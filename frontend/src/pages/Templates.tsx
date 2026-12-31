import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { tr } from "../i18n";
import { fmtDate, sourceLabel } from "../types";
import type { Template } from "../types";

export default function Templates() {
  const [templates, setTemplates] = useState<Template[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.listTemplates().then(setTemplates).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="page">
      <div className="page-head">
        <h1>{tr("Templates")}</h1>
        <Link className="btn btn-primary" to="/templates/new">
          {tr("New template")}
        </Link>
      </div>

      {error && (
        <p className="error" role="alert">
          {tr("Couldn't load templates:")} {error}
        </p>
      )}
      {!templates && !error && <p className="muted">{tr("Loading…")}</p>}

      {templates && templates.length === 0 && (
        <div className="empty">
          <p>{tr("No templates yet.")}</p>
          <p className="muted">
            {tr("A template turns a sample document into a form. Add a sample once, then fill in its fields to produce a ready-to-send Word file.")}
          </p>
          <Link className="btn btn-primary" to="/templates/new">
            {tr("Create your first template")}
          </Link>
        </div>
      )}

      {templates && templates.length > 0 && (
        <ul className="list">
          <li className="row row-template row-th" aria-hidden>
            <span>{tr("Name")}</span>
            <span>{tr("Made from")}</span>
            <span>{tr("Fields")}</span>
            <span>{tr("Last changed")}</span>
          </li>
          {templates.map((t) => (
            <li key={t.id}>
              <Link className="row row-template" to={`/templates/${t.id}`}>
                <span className="row-name">{t.name}</span>
                <span className="muted">{sourceLabel(t.source_kind)}</span>
                <span className="muted">{t.field_count}</span>
                <span className="muted">{fmtDate(t.updated_at)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
