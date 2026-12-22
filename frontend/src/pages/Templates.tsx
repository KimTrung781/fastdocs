import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { SOURCE_LABEL, fmtDate } from "../types";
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
        <h1>Templates</h1>
        <Link className="btn btn-primary" to="/templates/new">
          New template
        </Link>
      </div>

      {error && (
        <p className="error" role="alert">
          Couldn't load templates: {error}
        </p>
      )}
      {!templates && !error && <p className="muted">Loading…</p>}

      {templates && templates.length === 0 && (
        <div className="empty">
          <p>No templates yet.</p>
          <p className="muted">
            A template turns a sample document into a form. Add a sample once, then fill in its fields to produce a
            ready-to-send Word file.
          </p>
          <Link className="btn btn-primary" to="/templates/new">
            Create your first template
          </Link>
        </div>
      )}

      {templates && templates.length > 0 && (
        <ul className="list">
          <li className="row row-template row-th" aria-hidden>
            <span>Name</span>
            <span>Made from</span>
            <span>Fields</span>
            <span>Last changed</span>
          </li>
          {templates.map((t) => (
            <li key={t.id}>
              <Link className="row row-template" to={`/templates/${t.id}`}>
                <span className="row-name">{t.name}</span>
                <span className="muted">{SOURCE_LABEL[t.source_kind]}</span>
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
