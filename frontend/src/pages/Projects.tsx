import { Search } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import ProjectModal from "../components/ProjectModal";
import StatusPill from "../components/StatusPill";
import { DOC_SLOTS, STATUSES, STATUS_LABEL, fmtDay } from "../types";
import type { Project, Status, Tab } from "../types";

export default function Projects() {
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") ?? "") as Status | "";
  const openId = params.get("open");
  const tab = (params.get("tab") ?? "details") as Tab;

  const [q, setQ] = useState("");
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api
      .listProjects(q, status || undefined)
      .then(setProjects)
      .catch((e: Error) => setError(e.message));
  }, [q, status]);

  useEffect(() => {
    const t = setTimeout(load, 150); // debounce typing in the search box
    return () => clearTimeout(t);
  }, [load]);

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  const closeModal = () => {
    const next = new URLSearchParams(params);
    next.delete("open");
    next.delete("tab");
    setParams(next, { replace: true });
  };

  return (
    <div className="page">
      <div className="page-head">
        <h1>Project overview</h1>
        <Link className="btn btn-primary" to="/projects/new">
          New project
        </Link>
      </div>

      <div className="toolbar">
        <label className="search">
          <Search size={16} aria-hidden />
          <input
            placeholder="Search by project name"
            aria-label="Search by project name"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <select
          aria-label="Filter by status"
          value={status}
          onChange={(e) => setParam("status", e.target.value)}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <p className="error" role="alert">
          Couldn't load projects: {error}
        </p>
      )}
      {!projects && !error && <p className="muted">Loading…</p>}

      {projects && projects.length === 0 && (
        <div className="empty">
          <p>{q || status ? "No projects match this search." : "No projects yet."}</p>
          {!q && !status && (
            <Link className="btn btn-primary" to="/projects/new">
              Create a project
            </Link>
          )}
        </div>
      )}

      {projects && projects.length > 0 && (
        <ul className="list">
          <li className="row row-head" aria-hidden>
            <span>Name</span>
            <span>Status</span>
            <span>Documents</span>
            <span>Day started</span>
            <span>Day ended</span>
          </li>
          {projects.map((p) => (
            <li key={p.id}>
              <button className="row row-project" onClick={() => setParam("open", String(p.id))}>
                <span className="row-name">{p.name}</span>
                <StatusPill status={p.status} />
                <span className="muted">
                  {p.documents.length} of {DOC_SLOTS}
                </span>
                <span className="muted">{fmtDay(p.started_at)}</span>
                <span className="muted">{fmtDay(p.ended_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {openId && (
        <ProjectModal
          key={openId}
          id={Number(openId)}
          initialTab={tab}
          onClose={closeModal}
          onChanged={load}
        />
      )}
    </div>
  );
}
