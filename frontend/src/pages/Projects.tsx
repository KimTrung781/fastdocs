import { Search } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import ProjectModal from "../components/ProjectModal";
import StatusPill from "../components/StatusPill";
import { tr } from "../i18n";
import { DOC_SLOTS, STATUSES, fmtDay, fmtVnd, statusLabel, todayIso } from "../types";
import type { Project, SortBy, Status, Tab } from "../types";

/** The day a payment was made, or a reminder when the status says it was made but no day is entered. */
function PaymentDay({ day, due, amount }: { day: string | null; due: boolean; amount: number }) {
  if (day) {
    const toCome = day > todayIso();
    return (
      <span className={toCome ? "muted" : "paid"} title={toCome ? tr("Still to come") : amount ? fmtVnd(amount) : undefined}>
        {fmtDay(day)}
      </span>
    );
  }
  if (due)
    return (
      <span className="no-date" title={tr("Open the project and enter this payment date")}>
        {tr("No date")}
      </span>
    );
  return <span className="muted">—</span>;
}

/** True once the project's status has reached this payment (the statuses are listed in working order). */
const reached = (status: Status, payment: Status) => STATUSES.indexOf(status) >= STATUSES.indexOf(payment);

export default function Projects() {
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") ?? "") as Status | "";
  const sort: SortBy = params.get("sort") === "started" ? "started" : "service";
  const openId = params.get("open");
  const tab = (params.get("tab") ?? "details") as Tab;

  const [q, setQ] = useState("");
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState("");

  const asked = useRef(0);
  const load = useCallback(() => {
    const question = ++asked.current; // an earlier, slower answer must not replace a later one
    api
      .listProjects(q, status || undefined, sort)
      .then((found) => {
        if (question !== asked.current) return;
        setProjects(found);
        setError("");
      })
      .catch((e: Error) => question === asked.current && setError(e.message));
  }, [q, status, sort]);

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
    <div className="page wide">
      <div className="page-head">
        <h1>{tr("Project overview")}</h1>
        <Link className="btn btn-primary" to="/projects/new">
          {tr("New project")}
        </Link>
      </div>

      <div className="toolbar">
        <label className="search">
          <Search size={16} aria-hidden />
          <input
            placeholder={tr("Search by name, service, invoice or description")}
            aria-label={tr("Search by name, service, invoice or description")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <select
          aria-label={tr("Filter by status")}
          value={status}
          onChange={(e) => setParam("status", e.target.value)}
        >
          <option value="">{tr("All statuses")}</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {statusLabel(s)}
            </option>
          ))}
        </select>
        <select
          aria-label={tr("Sort by")}
          value={sort}
          onChange={(e) => setParam("sort", e.target.value === "started" ? "started" : "")}
        >
          <option value="service">{tr("Sort by service type")}</option>
          <option value="started">{tr("Sort by day started")}</option>
        </select>
      </div>

      {error && (
        <p className="error" role="alert">
          {tr("Couldn't load projects:")} {error}
        </p>
      )}
      {!projects && !error && <p className="muted">{tr("Loading…")}</p>}

      {projects && projects.length === 0 && (
        <div className="empty">
          <p>{q || status ? tr("No projects match this search.") : tr("No projects yet.")}</p>
          {!q && !status && (
            <Link className="btn btn-primary" to="/projects/new">
              {tr("Create a project")}
            </Link>
          )}
        </div>
      )}

      {projects && projects.length > 0 && (
        <ul className="list project-list">
          <li className="row row-head" aria-hidden>
            <span>{tr("Name")}</span>
            <span>{tr("Service type")}</span>
            <span>{tr("Status")}</span>
            <span>{tr("1st payment|column")}</span>
            <span>{tr("2nd payment|column")}</span>
            <span>{tr("Documents")}</span>
            <span>{tr("Day started")}</span>
            <span>{tr("Day ended")}</span>
          </li>
          {projects.map((p) => (
            <li key={p.id}>
              <button className="row row-project" onClick={() => setParam("open", String(p.id))}>
                <span className="row-name" title={p.name}>{p.name}</span>
                <span className="muted clip" title={p.service_type}>{p.service_type}</span>
                <StatusPill status={p.status} />
                <PaymentDay day={p.first_payment_at} amount={p.first_payment_amount} due={reached(p.status, "first_payment_done")} />
                <PaymentDay day={p.second_payment_at} amount={p.second_payment_amount} due={reached(p.status, "second_payment_done")} />
                <span className="muted">
                  {p.documents.length}/{DOC_SLOTS}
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
