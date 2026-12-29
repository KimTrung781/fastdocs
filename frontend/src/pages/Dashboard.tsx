import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import StatusPill from "../components/StatusPill";
import { STATUSES, STATUS_LABEL, fmtDate } from "../types";
import type { DashboardData } from "../types";

export default function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.dashboard().then(setData).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="page">
      <div className="page-head">
        <h1>Dashboard</h1>
        <Link className="btn btn-primary" to="/projects/new">
          New project
        </Link>
      </div>

      {error && (
        <p className="error" role="alert">
          Couldn't load the dashboard: {error}. Check that the WiWiPhotography service is running.
        </p>
      )}
      {!data && !error && <p className="muted">Loading…</p>}

      {data && data.total === 0 && (
        <div className="empty">
          <p>No projects yet.</p>
          <p className="muted">Create a project, add its documents, and WiWiPhotography will pull the details out for you.</p>
          <Link className="btn btn-primary" to="/projects/new">
            Create your first project
          </Link>
        </div>
      )}

      {data && data.total > 0 && (
        <>
          <div className="stats">
            {STATUSES.map((s) => (
              <Link key={s} to={`/projects?status=${s}`} className="stat">
                <span className="stat-n">{data.counts[s]}</span>
                <span className="stat-l">{STATUS_LABEL[s]}</span>
              </Link>
            ))}
          </div>

          <h2>Recently changed</h2>
          <ul className="list">
            {data.recent.map((p) => (
              <li key={p.id}>
                <Link className="row row-recent" to={`/projects?open=${p.id}`}>
                  <span className="row-name">{p.name}</span>
                  <StatusPill status={p.status} />
                  <span className="muted">{fmtDate(p.updated_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
