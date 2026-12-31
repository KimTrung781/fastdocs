import { X } from "lucide-react";
import { Fragment, useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { STATUSES, amountOf, amountText, asAmount, fmtDate, fmtVnd, statusLabel, todayIso } from "../types";
import type { Project, Status, Tab } from "../types";
import DateField from "./DateField";
import DocumentsTab from "./DocumentsTab";
import FormattedInput from "./FormattedInput";
import ParametersTab from "./ParametersTab";
import ServiceTypeField from "./ServiceTypeField";
import { ask, asking } from "../ask";
import { isDay, wrongDay } from "../dates";
import { useAskBeforeClosing } from "../hooks";
import { tr } from "../i18n";
import type { Text } from "../i18n";

interface Props {
  id: number;
  initialTab?: Tab;
  onClose: () => void;
  onChanged: () => void;
}

// each payment: its day, its amount, and the status that means it has been made
const PAYMENTS = [
  { day: "first_payment_at", amount: "first_payment_amount", status: "first_payment_done", dayLabel: "1st payment date", amountLabel: "1st payment amount" },
  { day: "second_payment_at", amount: "second_payment_amount", status: "second_payment_done", dayLabel: "2nd payment date", amountLabel: "2nd payment amount" },
] as const;

const NOT_FILLED = { first_payment_at: false, second_payment_at: false };

const TABS = [
  { id: "details", label: "Details" },
  { id: "documents", label: "Documents" },
  { id: "parameters", label: "Parameters" },
] as const satisfies { id: Tab; label: Text }[];

export default function ProjectModal({ id, initialTab = "details", onClose, onChanged }: Props) {
  const [tab, setTab] = useState<Tab>(initialTab);
  const [project, setProject] = useState<Project | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    status: "started" as Status,
    started_at: "",
    ended_at: "",
    service_type: "",
    invoice_number: "",
    first_payment_at: "",
    second_payment_at: "",
    contract_value: "",
    first_payment_amount: "",
    second_payment_amount: "",
  });
  // payment days the dialog filled in with today, and that have not been saved or touched since
  const [autoFilled, setAutoFilled] = useState(NOT_FILLED);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // The first load fills the form; later reloads must not overwrite what the person is typing.
  useEffect(() => {
    api
      .getProject(id)
      .then((p) => {
        setProject(p);
        setForm({
          name: p.name,
          description: p.description,
          status: p.status,
          started_at: p.started_at,
          ended_at: p.ended_at ?? "",
          service_type: p.service_type,
          invoice_number: p.invoice_number,
          first_payment_at: p.first_payment_at ?? "",
          second_payment_at: p.second_payment_at ?? "",
          contract_value: amountText(p.contract_value),
          first_payment_amount: amountText(p.first_payment_amount),
          second_payment_amount: amountText(p.second_payment_amount),
        });
      })
      .catch((e: Error) => setError(e.message));
  }, [id]);

  const reload = useCallback(() => {
    api
      .getProject(id)
      .then(setProject)
      .catch((e: Error) => setError(e.message));
  }, [id]);

  // While any document is being read, check back every couple of seconds.
  const scanning = project?.documents.some((d) => d.status === "queued" || d.status === "processing") ?? false;
  useEffect(() => {
    if (!scanning) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [scanning, reload]);

  // Tell the project list once scanning finishes, so its document counts stay right.
  useEffect(() => {
    if (project && !scanning) onChanged();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scanning]);

  const docsKey = project ? project.documents.map((d) => `${d.id}:${d.status}`).join(",") : "";
  const dirty =
    project !== null &&
    (form.name !== project.name ||
      form.description !== project.description ||
      form.status !== project.status ||
      form.started_at !== project.started_at ||
      form.ended_at !== (project.ended_at ?? "") ||
      form.service_type !== project.service_type ||
      form.invoice_number !== project.invoice_number ||
      form.first_payment_at !== (project.first_payment_at ?? "") ||
      form.second_payment_at !== (project.second_payment_at ?? "") ||
      amountOf(form.contract_value) !== project.contract_value ||
      amountOf(form.first_payment_amount) !== project.first_payment_amount ||
      amountOf(form.second_payment_amount) !== project.second_payment_amount);

  useAskBeforeClosing(dirty);

  // Closing the window must not silently throw away what was just typed.
  const requestClose = useCallback(async () => {
    // On the other tabs a box saves its text when it is left. Closing with Esc or a click beside the window does not
    // leave it, so that is done here.
    if (tab !== "details") (document.activeElement as HTMLElement | null)?.blur();
    if (dirty && !(await ask(tr("Close without saving your changes?"), tr("Close without saving")))) return;
    onClose();
  }, [dirty, onClose, tab]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || asking()) return;
      e.preventDefault(); // or the same key press would also dismiss the question it opens
      void requestClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [requestClose]);

  // The end date exists only while a project is ended: filled with today on ending, cleared otherwise.
  // Moving on to "1st payment" or "2nd payment" fills that payment's day with today. It can be changed, and it
  // is taken out again if the status is put back before saving.
  function changeStatus(status: Status) {
    const next = { ...form, status, ended_at: status === "ended" ? form.ended_at || todayIso() : "" };
    const filled = { ...autoFilled };
    const rank = STATUSES.indexOf(status);
    for (const payment of PAYMENTS) {
      if (filled[payment.day] && rank < STATUSES.indexOf(payment.status)) {
        next[payment.day] = "";
        filled[payment.day] = false;
      } else if (status === payment.status && !next[payment.day] && project && rank > STATUSES.indexOf(project.status)) {
        next[payment.day] = todayIso();
        filled[payment.day] = true;
      }
    }
    setForm(next);
    setAutoFilled(filled);
  }

  async function save() {
    if (!form.name.trim()) {
      setError(tr("Give the project a name to continue."));
      return;
    }
    const wrong = wrongDay({
      [tr("Day started")]: form.started_at,
      [tr("Day ended")]: form.ended_at,
      [tr("1st payment date")]: form.first_payment_at,
      [tr("2nd payment date")]: form.second_payment_at,
    });
    if (wrong) {
      setError(wrong);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const updated = await api.updateProject(id, {
        name: form.name.trim(),
        description: form.description,
        status: form.status,
        started_at: form.started_at || undefined,
        ended_at: form.status === "ended" ? form.ended_at || null : null,
        service_type: form.service_type,
        invoice_number: form.invoice_number,
        first_payment_at: form.first_payment_at || null,
        second_payment_at: form.second_payment_at || null,
        contract_value: amountOf(form.contract_value),
        first_payment_amount: amountOf(form.first_payment_amount),
        second_payment_amount: amountOf(form.second_payment_amount),
      });
      setProject(updated);
      setAutoFilled(NOT_FILLED);
      setForm((f) => ({
        ...f,
        name: updated.name,
        started_at: updated.started_at,
        ended_at: updated.ended_at ?? "",
        service_type: updated.service_type, // the server trims these
        invoice_number: updated.invoice_number,
      }));
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!project || !(await ask(tr('Delete "{name}" and its documents? This can\'t be undone.', { name: project.name }), tr("Delete project")))) return;
    setBusy(true);
    try {
      await api.deleteProject(id);
      onChanged();
      onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const value = amountOf(form.contract_value);
  // a payment counts as received once its day is entered and that day has come
  const today = todayIso();
  const received = PAYMENTS.reduce((sum, p) => sum + (isDay(form[p.day]) && form[p.day] <= today ? amountOf(form[p.amount]) : 0), 0);

  const docsChanged = () => {
    reload();
    onChanged();
  };

  return (
    <div
      className="backdrop"
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget) return;
        e.preventDefault(); // keeps the focus on the question, if one is asked
        void requestClose();
      }}
    >
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-title">
        <div className="dialog-head">
          <h2 id="dlg-title">{project ? project.name : tr("Project")}</h2>
          <button className="icon-btn" onClick={requestClose} aria-label={tr("Close")}>
            <X size={18} />
          </button>
        </div>

        {project && (
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                className="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
              >
                {tr(t.label)}
              </button>
            ))}
          </div>
        )}

        {!project && !error && <p className="muted pad">{tr("Loading…")}</p>}
        {error && (
          <p className="error pad" role="alert">
            {error}
          </p>
        )}

        {project && (
          <div className="dialog-body" role="tabpanel">
            {tab === "details" && (
              <>
                <section className="fields fields-3">
                  <label className="wide">
                    {tr("Name")}
                    <input autoFocus maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                  </label>
                  <label>
                    {tr("Status")}
                    <select value={form.status} onChange={(e) => changeStatus(e.target.value as Status)}>
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {statusLabel(s)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {tr("Day started")}
                    <DateField value={form.started_at} onChange={(started_at) => setForm({ ...form, started_at })} />
                  </label>
                  <label>
                    {tr("Day ended")}
                    <DateField
                      value={form.ended_at}
                      min={form.started_at}
                      disabled={form.status !== "ended"}
                      onChange={(ended_at) => setForm({ ...form, ended_at })}
                    />
                  </label>
                  <ServiceTypeField value={form.service_type} onChange={(v) => setForm({ ...form, service_type: v })} />
                </section>

                <section className="payments" aria-label={tr("Payment")}>
                  <h3>{tr("Payment")}</h3>
                  <div className="fields fields-2">
                    <label>
                      {tr("Contract value")} (VND)
                      <FormattedInput
                        inputMode="numeric"
                        format={asAmount}
                        value={form.contract_value}
                        onChange={(contract_value) => setForm({ ...form, contract_value })}
                      />
                    </label>
                    <label>
                      {tr("Invoice number")}
                      <input
                        maxLength={60}
                        value={form.invoice_number}
                        onChange={(e) => setForm({ ...form, invoice_number: e.target.value })}
                      />
                    </label>
                    {PAYMENTS.map((payment) => (
                      <Fragment key={payment.day}>
                        <div className="field">
                          <label>
                            {tr(payment.dayLabel)}
                            <DateField
                              value={form[payment.day]}
                              onChange={(day) => {
                                setForm({ ...form, [payment.day]: day });
                                setAutoFilled({ ...autoFilled, [payment.day]: false });
                              }}
                            />
                          </label>
                          {autoFilled[payment.day] && <small className="muted">{tr("Filled in with today. Change it if needed.")}</small>}
                          {isDay(form[payment.day]) && form[payment.day] > today && (
                            <small className="warn">{tr("This day is still to come, so it does not count as received yet.")}</small>
                          )}
                        </div>
                        <div className="field">
                          <label>
                            {tr(payment.amountLabel)} (VND)
                            <FormattedInput
                              inputMode="numeric"
                              format={asAmount}
                              value={form[payment.amount]}
                              onChange={(amount) => setForm({ ...form, [payment.amount]: amount })}
                            />
                          </label>
                          {amountOf(form[payment.amount]) > 0 && !form[payment.day] && (
                            <small className="warn">{tr("Counted as received once its date is entered.")}</small>
                          )}
                        </div>
                      </Fragment>
                    ))}
                  </div>
                  <p className="money-line" data-testid="money-line">
                    {value === 0 && received === 0 && (
                      <span className="muted">{tr("Enter the contract value to see what is still owed.")}</span>
                    )}
                    {received > 0 && <span>{tr("Received {amount}", { amount: fmtVnd(received) })}</span>}
                    {value > 0 && received <= value && <strong>{tr("Still owed {amount}", { amount: fmtVnd(value - received) })}</strong>}
                    {value > 0 && received > value && (
                      <span className="warn">{tr("That is {amount} more than the contract value.", { amount: fmtVnd(received - value) })}</span>
                    )}
                  </p>
                </section>

                <section className="fields">
                  <label className="wide">
                    {tr("Description")}
                    <textarea
                      rows={4}
                      value={form.description}
                      onChange={(e) => setForm({ ...form, description: e.target.value })}
                    />
                  </label>
                </section>
                <p className="muted small">
                  {tr("Created {created}. Last changed {changed}.", { created: fmtDate(project.created_at), changed: fmtDate(project.updated_at) })}
                </p>
              </>
            )}
            {tab === "documents" && <DocumentsTab project={project} onChanged={docsChanged} />}
            {tab === "parameters" && <ParametersTab project={project} refreshKey={docsKey} />}
          </div>
        )}

        {project && tab === "details" && (
          <div className="dialog-foot">
            <button className="btn btn-danger" onClick={remove} disabled={busy}>
              {tr("Delete project")}
            </button>
            <button className="btn btn-primary" onClick={save} disabled={busy || !dirty}>
              {tr("Save changes")}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
