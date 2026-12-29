import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import StatusPill from "../components/StatusPill";
import { readyText } from "../desktop";
import { STATUSES, STATUS_LABEL, fmtDay, fmtVnd } from "../types";
import type { EventCounts, PeriodKind, Stats } from "../types";

const COUNTS: { key: keyof EventCounts; label: string }[] = [
  { key: "started", label: "Projects started" },
  { key: "first_payments", label: "1st payments" },
  { key: "second_payments", label: "2nd payments" },
  { key: "ended", label: "Projects ended" },
];

const monthName = (m: number) => new Date(2000, m - 1, 1).toLocaleDateString("en", { month: "long" });

export default function Export() {
  const [now] = useState(() => new Date()); // when the page was opened: the app can stay open over New Year
  const [kind, setKind] = useState<PeriodKind>("month");
  const [year, setYear] = useState(now.getFullYear());
  const [index, setIndex] = useState(now.getMonth() + 1);
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let current = true; // ignore a slow answer for a period that is no longer chosen
    setDone("");
    api
      .stats(kind, year, index)
      .then((s) => {
        if (!current) return;
        setStats(s);
        setError("");
      })
      .catch((e: Error) => current && setError(e.message));
    return () => {
      current = false;
    };
  }, [kind, year, index]);

  function changeKind(next: PeriodKind) {
    if (next === kind) return;
    // stay around the same time of year
    setIndex(next === "quarter" ? Math.ceil(index / 3) : (index - 1) * 3 + 1);
    setKind(next);
  }

  async function save() {
    setBusy(true);
    setError("");
    setDone("");
    try {
      setDone(readyText(await api.downloadStats(kind, year, index)));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const years = Array.from({ length: now.getFullYear() + 1 - 2015 + 1 }, (_, i) => now.getFullYear() + 1 - i);

  return (
    <div className="page">
      <div className="page-head">
        <h1>Export statistics</h1>
      </div>

      <div className="period">
        <label>
          Period
          <select value={kind} onChange={(e) => changeKind(e.target.value as PeriodKind)}>
            <option value="month">Month</option>
            <option value="quarter">Quarter</option>
          </select>
        </label>
        <label>
          {kind === "month" ? "Month" : "Quarter"}
          <select value={index} onChange={(e) => setIndex(Number(e.target.value))}>
            {Array.from({ length: kind === "month" ? 12 : 4 }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>
                {kind === "month" ? monthName(n) : `Q${n}`}
              </option>
            ))}
          </select>
        </label>
        <label>
          Year
          <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {years.map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        <button className="btn btn-primary" onClick={save} disabled={busy || !stats}>
          {busy ? "Creating…" : "Export to Excel"}
        </button>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {done && <p className="ok">{done}</p>}

      {stats && (
        <>
          <h2>{stats.period.label}</h2>
          <p className="muted small">
            {fmtDay(stats.period.start)} to {fmtDay(stats.period.end)}. Payments are counted by the payment dates entered
            in each project. Money received is what was paid in this period; money still owed is as of today.
          </p>
          <div className="stats">
            {COUNTS.map(({ key, label }) => (
              <div key={key} className="stat">
                <span className="stat-n">{stats.totals[key]}</span>
                <span className="stat-l">{label}</span>
              </div>
            ))}
          </div>

          <div className="stats money">
            <div className="stat">
              <span className="stat-n" data-testid="money-received">
                {fmtVnd(stats.money.received)}
              </span>
              <span className="stat-l">Received in this period</span>
              <span className="muted small">
                1st {fmtVnd(stats.money.received_first)}, 2nd {fmtVnd(stats.money.received_second)}
              </span>
            </div>
            <div className="stat">
              <span className="stat-n">{fmtVnd(stats.money.contracted)}</span>
              <span className="stat-l">Contract value of projects started</span>
            </div>
            <div className="stat">
              <span className="stat-n" data-testid="money-owed">
                {fmtVnd(stats.owed.total)}
              </span>
              <span className="stat-l">Still owed today, all projects</span>
            </div>
          </div>
          {stats.payments_without_amount > 0 && (
            <p className="warn small">
              Payments dated in this period with no amount entered: {stats.payments_without_amount}. They add nothing to the money
              received.
            </p>
          )}
          {stats.owed.amount_without_date > 0 && (
            <p className="warn small">
              Payments with an amount but no date: {stats.owed.amount_without_date}. They still count as not received.
            </p>
          )}
          {stats.owed.still_to_come > 0 && (
            <p className="warn small">
              Payments dated after today: {stats.owed.still_to_come}. They count as received once that day has come.
            </p>
          )}
          {stats.owed.without_value > 0 && (
            <p className="muted small">
              Projects with no contract value: {stats.owed.without_value}. They are not part of the amount owed.
            </p>
          )}

          {stats.projects.length === 0 && <p className="muted">Nothing happened in this period.</p>}

          {stats.projects.length > 0 && (
            <>
              {stats.totals.started > 0 && (
                <>
                  <h2>Projects started in this period, by status now</h2>
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          {STATUSES.map((s) => (
                            <th key={s}>{STATUS_LABEL[s]}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          {STATUSES.map((s) => (
                            <td key={s}>{stats.started_by_status[s]}</td>
                          ))}
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </>
              )}

              <h2>By service type</h2>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Service type</th>
                      {COUNTS.map((c) => (
                        <th key={c.key} className="num">
                          {c.label}
                        </th>
                      ))}
                      <th className="num">Received</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.by_service.map((s) => (
                      <tr key={s.service_type}>
                        <td>{s.service_type || "No service type"}</td>
                        {COUNTS.map((c) => (
                          <td key={c.key} className="num">
                            {s[c.key]}
                          </td>
                        ))}
                        <td className="num">{fmtVnd(s.received)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <h2>Projects</h2>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Status</th>
                      <th>What happened</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.projects.map((p) => (
                      <tr key={p.id}>
                        <td>{p.name}</td>
                        <td>
                          <StatusPill status={p.status} />
                        </td>
                        <td className="muted">{p.activity.join(", ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {stats.owed.projects.length > 0 && (
            <>
              <h2>Still owed, as of today</h2>
              <div className="table-wrap">
                <table className="table" data-testid="owed">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Service type</th>
                      <th className="num">Contract value</th>
                      <th className="num">Received</th>
                      <th className="num">Still owed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.owed.projects.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <Link to={`/projects?open=${p.id}&tab=details`}>{p.name}</Link>
                        </td>
                        <td className="muted">{p.service_type}</td>
                        <td className="num">{fmtVnd(p.contract_value)}</td>
                        <td className="num">{fmtVnd(p.received)}</td>
                        <td className="num">{fmtVnd(p.still_owed)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
