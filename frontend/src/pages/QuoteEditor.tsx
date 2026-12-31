import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import DateField from "../components/DateField";
import FormattedInput from "../components/FormattedInput";
import ServiceTypeField from "../components/ServiceTypeField";
import { amountOf as priceOf, asAmount, fmtVnd, lineTotal, todayIso, vatOf } from "../types";
import type { Project, Quote, QuoteFields } from "../types";
import { ask } from "../ask";
import { wrongDay } from "../dates";
import { readyText } from "../desktop";
import { useAskBeforeLeaving, useStillHere } from "../hooks";
import { tr } from "../i18n";

/** Quantity and price are kept as typed text, so "12." or an empty box is possible while typing. */
interface Row {
  key: number;
  description: string;
  unit: string;
  qty: string;
  price: string;
}

type Head = Omit<QuoteFields, "items" | "vat_rate">;

let nextKey = 1;
const row = (description = "", unit = "", qty = "", price = ""): Row => ({ key: nextKey++, description, unit, qty, price });

const asPrice = (text: string, pasted?: boolean) => asAmount(text, pasted, 9); // up to 999,999,999 per unit
/** Quantity: digits with up to two decimals; a comma works as the decimal point too. */
const asQty = (text: string) => /^\d{0,4}(\.\d{0,2})?/.exec(text.replace(",", ".").replace(/[^\d.]/g, ""))?.[0] ?? "";
const asRate = (text: string) => /^\d{0,3}(\.\d{0,2})?/.exec(text.replace(",", ".").replace(/[^\d.]/g, ""))?.[0] ?? "";
const num = (text: string) => Number(text === "." ? 0 : text || 0);

const addDays = (iso: string, days: number) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
};
const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);

function split(q: Quote): { head: Head; rows: Row[]; rate: string } {
  const { items, vat_rate, customer_name, contact, customer_id, quote_number, quote_date, valid_date } = q;
  const { project_name, service_type, shooting_time, words_language, prepared_by, notes } = q;
  return {
    head: { customer_name, contact, customer_id, quote_number, quote_date, valid_date, project_name, service_type, shooting_time, words_language, prepared_by, notes },
    rows: items.length ? items.map((i) => row(i.description, i.unit, i.qty ? String(i.qty) : "", i.unit_price ? asPrice(String(i.unit_price)) : "")) : [row()],
    rate: String(vat_rate),
  };
}

export default function QuoteEditor() {
  const { id: param } = useParams();
  const navigate = useNavigate();
  const [id, setId] = useState<number | null>(param === "new" ? null : Number(param));
  const [head, setHead] = useState<Head | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [rate, setRate] = useState("8");
  const [words, setWords] = useState("");
  const [linked, setLinked] = useState<{ id: number; value: number } | null>(null); // the project made from this quotation
  const [projects, setProjects] = useState<Project[]>([]);
  const [others, setOthers] = useState<{ id: number; number: string }[]>([]); // to notice a number used twice
  const [saved, setSaved] = useState(""); // what the server has, to know whether anything changed
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const stillHere = useStillHere();

  const body = (h: Head, r: Row[], vat: string): QuoteFields => ({
    ...h,
    valid_date: h.valid_date || null,
    vat_rate: num(vat),
    items: r.map((x) => ({ description: x.description, unit: x.unit, qty: num(x.qty), unit_price: priceOf(x.price) })),
  });

  function show(q: Quote) {
    const s = split(q);
    setHead(s.head);
    setRows(s.rows);
    setRate(s.rate);
    setWords(q.words);
    setLinked(q.project_id === null ? null : { id: q.project_id, value: q.project_contract_value });
    setSaved(JSON.stringify(body(s.head, s.rows, s.rate)));
  }

  const loadNumbers = () => api.listQuotes().then((all) => setOthers(all.map((q) => ({ id: q.id, number: q.quote_number })))).catch(() => {});

  useEffect(() => {
    api.listProjects().then(setProjects).catch(() => {}); // only used for suggestions
    void loadNumbers();
    if (id !== null) {
      api.getQuote(id).then(show).catch((e: Error) => setError(e.message));
      return;
    }
    api
      .quoteDefaults()
      .then((d) => {
        const today = todayIso();
        const fresh: Head = {
          customer_name: "",
          contact: "",
          customer_id: "",
          quote_date: today,
          valid_date: addDays(today, 10),
          project_name: "",
          service_type: "",
          shooting_time: "",
          words_language: "vi",
          ...d,
        };
        const start = [row("F&B photo", "Photo"), row("Lifestyle photo", "Photo"), row("Reel", "Video")];
        setHead(fresh);
        setRows(start);
        setSaved(JSON.stringify(body(fresh, start, "8"))); // an untouched new form has nothing to lose
      })
      .catch((e: Error) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const unsaved = head !== null && JSON.stringify(body(head, rows, rate)) !== saved;
  useAskBeforeLeaving(unsaved, tr("Leave without saving this quotation?"));

  if (!head)
    return (
      <div className="page">
        {error ? (
          <p className="error" role="alert">
            {error} <Link to="/quotes">{tr("Back to quotations")}</Link>
          </p>
        ) : (
          <p className="muted">{tr("Loading…")}</p>
        )}
      </div>
    );

  const current = body(head, rows, rate);
  const dirty = JSON.stringify(current) !== saved;
  const amount = current.items.reduce((sum, i) => sum + lineTotal(i), 0);
  const vat = vatOf(amount, current.vat_rate);
  const usedTwice = head.quote_number.trim() !== "" && others.some((o) => o.id !== id && o.number === head.quote_number.trim());

  const set = (patch: Partial<Head>) => {
    setHead({ ...head, ...patch });
    setDone("");
  };
  const setRow = (key: number, patch: Partial<Row>) => {
    setRows((cur) => cur.map((r) => (r.key === key ? { ...r, ...patch } : r)));
    setDone("");
  };

  async function save(): Promise<number> {
    if (!head!.quote_date) throw new Error(tr("Choose the quote date."));
    const wrong = wrongDay({ [tr("Quote date")]: head!.quote_date, [tr("Valid date")]: head!.valid_date });
    if (wrong) throw new Error(wrong);
    if (current.vat_rate > 100) throw new Error(tr("VAT must be between 0 and 100 percent."));
    if (id !== null && !dirty) return id;
    const q = id === null ? await api.createQuote(current) : await api.updateQuote(id, current);
    show(q);
    if (id === null) {
      setId(q.id);
      if (stillHere.current) navigate(`/quotes/${q.id}`, { replace: true });
    }
    return q.id;
  }

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      setDone(await action());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  // Exporting saves first, so the file always matches what is on screen.
  const exportAs = (format: "xlsx" | "pdf") =>
    run(async () => readyText(await api.downloadQuote(await save(), format)));

  // Saves first, so the project gets what is on screen.
  const createProject = () =>
    run(async () => {
      const project = await api.projectFromQuote(await save());
      if (stillHere.current) navigate(`/projects?open=${project.id}&tab=details`);
      return "";
    });

  // The same once more, as a new quotation: for another customer, or with other prices. It is not saved until the person
  // says so. What is on the screen belongs to the first one, so that is saved before.
  const duplicate = () =>
    run(async () => {
      await save();
      const { quote_number } = await api.quoteDefaults();
      if (!stillHere.current) return "";
      const today = todayIso();
      const valid_date = head!.valid_date ? addDays(today, daysBetween(head!.quote_date, head!.valid_date)) : null;
      setId(null);
      setLinked(null);
      setWords("");
      setHead((now) => ({ ...now!, quote_number, quote_date: today, valid_date }));
      setSaved("");
      void loadNumbers(); // the first one may be new in there
      navigate("/quotes/new");
      document.querySelector(".main")?.scrollTo(0, 0);
      return tr("This is a copy. Change what is different, then save or export it.");
    });

  async function remove() {
    if (id === null || !(await ask(tr("Delete this quotation? This can't be undone."), tr("Delete")))) return;
    setBusy(true);
    try {
      await api.deleteQuote(id);
      navigate("/quotes");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  const field = (label: string, key: "customer_name" | "contact" | "customer_id" | "quote_number" | "shooting_time" | "prepared_by") => (
    <label>
      {label}
      <input value={head[key]} maxLength={key === "quote_number" ? 60 : key === "customer_id" ? 80 : 120} onChange={(e) => set({ [key]: e.target.value })} />
    </label>
  );

  return (
    <div className="page">
      <div className="page-head">
        <div className="title-block">
          <Link className="crumb" to="/quotes">
            {tr("Quotations")}
          </Link>
          <h1>{id === null ? tr("New quotation") : tr("Quotation {number}", { number: head.quote_number })}</h1>
        </div>
      </div>

      <div className="fields fields-3">
        {field(tr("Customer name"), "customer_name")}
        {field(tr("Contact"), "contact")}
        {field(tr("Customer ID"), "customer_id")}
        <div className="field">
          {field(tr("Quote number"), "quote_number")}
          {usedTwice && <small className="warn">{tr("Another quotation has this number too.")}</small>}
        </div>
        <label>
          {tr("Quote date")}
          <DateField value={head.quote_date} onChange={(quote_date) => set({ quote_date })} />
        </label>
        <label>
          {tr("Valid date")}
          <DateField min={head.quote_date} value={head.valid_date ?? ""} onChange={(valid_date) => set({ valid_date })} />
        </label>
        <label>
          {tr("Project")}
          <input list="quote-projects" maxLength={200} value={head.project_name} onChange={(e) => set({ project_name: e.target.value })} />
          <datalist id="quote-projects">
            {projects.map((p) => (
              <option key={p.id} value={p.name} />
            ))}
          </datalist>
        </label>
        {field(tr("Estimated shooting time"), "shooting_time")}
        {field(tr("Prepared by"), "prepared_by")}
        <ServiceTypeField value={head.service_type} onChange={(v) => set({ service_type: v })} hint={tr("For the project; not printed on the sheet.")} />
      </div>

      <h2>{tr("Items")}</h2>
      <div className="table-wrap">
        <table className="table quote-items">
          <thead>
            <tr>
              <th style={{ width: 34 }}>{tr("No")}</th>
              <th>{tr("Description")}</th>
              <th style={{ width: 104 }}>{tr("Unit")}</th>
              <th style={{ width: 90 }} className="num">
                {tr("Qty")}
              </th>
              <th style={{ width: 150 }} className="num">
                {tr("Unit price")} (VND)
              </th>
              <th style={{ width: 160 }} className="num">
                {tr("Total|items")}
              </th>
              <th style={{ width: 44 }} aria-label={tr("Remove")} />
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.key}>
                <td className="muted">{i + 1}</td>
                <td>
                  <input aria-label={`${tr("Description")} ${i + 1}`} maxLength={300} value={r.description} onChange={(e) => setRow(r.key, { description: e.target.value })} />
                </td>
                <td>
                  <input aria-label={`${tr("Unit")} ${i + 1}`} maxLength={40} value={r.unit} onChange={(e) => setRow(r.key, { unit: e.target.value })} />
                </td>
                <td>
                  <FormattedInput
                    className="num"
                    inputMode="decimal"
                    aria-label={`${tr("Quantity")} ${i + 1}`}
                    format={asQty}
                    typed={/[\d.,]/}
                    value={r.qty}
                    onChange={(qty) => setRow(r.key, { qty })}
                  />
                </td>
                <td>
                  <FormattedInput
                    className="num"
                    inputMode="numeric"
                    aria-label={`${tr("Unit price")} ${i + 1}`}
                    format={asPrice}
                    value={r.price}
                    onChange={(price) => setRow(r.key, { price })}
                  />
                </td>
                <td className="num" data-testid={`total-${i + 1}`}>
                  {fmtVnd(lineTotal(current.items[i]))}
                </td>
                <td>
                  <button className="icon-btn" aria-label={tr("Remove item {n}", { n: i + 1 })} onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>
                    <X size={16} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="quote-below">
        <button className="btn btn-quiet" disabled={rows.length >= 100} onClick={() => setRows([...rows, row()])}>
          {tr("Add item")}
        </button>
        <dl className="sums">
          <dt>{tr("Total amount")}</dt>
          <dd>{fmtVnd(amount)}</dd>
          <dt>
            {tr("VAT")}
            <FormattedInput aria-label={tr("VAT percent")} inputMode="decimal" format={asRate} typed={/[\d.,]/} value={rate} onChange={setRate} />%
          </dt>
          <dd>{fmtVnd(vat)}</dd>
          <dt className="grand">{tr("Grand total")}</dt>
          <dd className="grand">{fmtVnd(amount + vat)}</dd>
        </dl>
      </div>

      {linked && linked.value !== amount + vat && (
        <p className="note">
          {tr("The project made from this quotation has a contract value of {amount}. If the price changed, update it in the project.", { amount: fmtVnd(linked.value) })}
        </p>
      )}

      <h2>{tr("On the printed sheet")}</h2>
      <div className="fields">
        <label className="wide">
          {tr("Important notes (one per line)")}
          <textarea rows={5} maxLength={4000} value={head.notes} onChange={(e) => set({ notes: e.target.value })} />
        </label>
        <label>
          {tr("Amount in words")}
          <select value={head.words_language} onChange={(e) => set({ words_language: e.target.value as "vi" | "en" })}>
            <option value="vi">{tr("Vietnamese")}</option>
            <option value="en">{tr("English")}</option>
          </select>
        </label>
      </div>
      {!dirty && words && <p className="muted small">{words}</p>}

      <div className="actions">
        <button className="btn btn-primary" disabled={busy} onClick={() => exportAs("pdf")}>
          {tr("Export PDF")}
        </button>
        <button className="btn btn-primary" disabled={busy} onClick={() => exportAs("xlsx")}>
          {tr("Export Excel")}
        </button>
        {linked ? (
          <Link className="btn btn-quiet" to={`/projects?open=${linked.id}&tab=details`}>
            {tr("Open project")}
          </Link>
        ) : (
          <button className="btn btn-quiet" disabled={busy} onClick={createProject}>
            {tr("Create project")}
          </button>
        )}
        <button className="btn btn-quiet" disabled={busy || (id !== null && !dirty)} onClick={() => run(async () => (await save(), tr("Saved.")))}>
          {tr("Save")}
        </button>
        {id !== null && (
          <button className="btn btn-quiet" disabled={busy} title={tr("Make a new quotation that starts as a copy of this one")} onClick={duplicate}>
            {tr("Duplicate")}
          </button>
        )}
        {id !== null && (
          <button className="btn btn-danger" disabled={busy} onClick={remove}>
            {tr("Delete")}
          </button>
        )}
        {error && (
          <span className="error" role="alert">
            {error}
          </span>
        )}
        {done && <span className="ok">{done}</span>}
      </div>
    </div>
  );
}
