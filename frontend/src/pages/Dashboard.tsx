import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import StatusPill from "../components/StatusPill";
import { STATUSES, STATUS_LABEL, fmtDate, fmtDateTime } from "../types";
import type { DashboardData } from "../types";

const REMIND_AFTER_DAYS = 30;

/** Everything is on one computer only, until a backup is made. */
function BackupReminder({ last }: { last: string | null }) {
  const days = last ? Math.floor((Date.now() - new Date(last).getTime()) / 86_400_000) : null;
  if (days !== null && days < REMIND_AFTER_DAYS) return null;
  return (
    <p className="note reminder">
      {days === null ? "WiWiPhotography does not know of any saved backup yet." : `Your last backup is ${days} days old.`} If this computer breaks, everything in
      WiWiPhotography is lost. <Link to="/backup">Back up now</Link>
    </p>
  );
}

/** The data file was damaged and the app helped itself (backend/app/rescue.py). Something may be missing now. */
function Rescued({ copyOf, onSeen }: { copyOf: string | null; onSeen: () => void }) {
  return (
    <div className="note rescued" role="alert">
      <p>
        <strong>The data file of WiWiPhotography was damaged.</strong> A power cut or a failing disk can do that.{" "}
        {copyOf
          ? `The app went back to the copy it made on ${fmtDateTime(copyOf)}. Check what was entered or changed after that.`
          : "There was no copy of it on this computer, so the app starts empty. If you have saved a backup, open Backup and restore it."}
      </p>
      <button className="btn btn-quiet" onClick={onSeen}>
        OK
      </button>
    </div>
  );
}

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
          Couldn't load the dashboard. {error}
        </p>
      )}
      {!data && !error && <p className="muted">Loading…</p>}

      {data?.rescued && (
        <Rescued
          copyOf={data.rescued.copy_of}
          onSeen={() => {
            setData({ ...data, rescued: null });
            api.rescuedSeen().catch(() => {}); // then it is shown once more
          }}
        />
      )}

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

          <BackupReminder last={data.last_backup_at} />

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
