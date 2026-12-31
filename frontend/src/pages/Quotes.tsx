import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { tr } from "../i18n";
import { fmtDay, fmtVnd } from "../types";
import type { QuoteSummary } from "../types";

const small = (text: string) => text.normalize("NFC").toLowerCase().split(/\s+/).join(" ").trim();
const withoutMarks = (text: string) => small(text).replace(/đ/g, "d").normalize("NFD").replace(/\p{M}/gu, "");

/** "duc" finds "Đức", but someone who types "đức" means that. The same rule as found_in() on the server. */
function foundIn(typed: string, ...texts: string[]) {
  const needle = small(typed);
  const form = withoutMarks(needle) === needle ? withoutMarks : small;
  return texts.some((text) => form(text).includes(needle));
}

export default function Quotes() {
  const [quotes, setQuotes] = useState<QuoteSummary[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.listQuotes().then(setQuotes).catch((e: Error) => setError(e.message));
  }, []);

  const found = quotes?.filter((x) => foundIn(q, x.quote_number, x.customer_name, x.project_name));

  return (
    <div className="page">
      <div className="page-head">
        <h1>{tr("Quotations")}</h1>
        <Link className="btn btn-primary" to="/quotes/new">
          {tr("New quotation")}
        </Link>
      </div>
      {error && (
        <p className="error" role="alert">
          {tr("Couldn't load quotations:")} {error}
        </p>
      )}
      {!quotes && !error && <p className="muted">{tr("Loading…")}</p>}
      {quotes && quotes.length === 0 && (
        <div className="empty">
          <p>{tr("No quotations yet.")}</p>
          <p className="muted">{tr("Enter prices and quantities; the totals, VAT and amount in words are filled in for you.")}</p>
          <Link className="btn btn-primary" to="/quotes/new">
            {tr("Create your first quotation")}
          </Link>
        </div>
      )}
      {quotes && quotes.length > 0 && (
        <div className="toolbar">
          <label className="search">
            <Search size={16} aria-hidden />
            <input placeholder={tr("Search by number, customer or project")} aria-label={tr("Search by number, customer or project")} value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
        </div>
      )}
      {quotes && quotes.length > 0 && found?.length === 0 && (
        <div className="empty">
          <p>{tr("No quotations match this search.")}</p>
        </div>
      )}
      {found && found.length > 0 && (
        <ul className="list">
          <li className="row row-quote row-th" aria-hidden>
            <span>{tr("Number")}</span>
            <span>{tr("Customer")}</span>
            <span>{tr("Project")}</span>
            <span>{tr("Date")}</span>
            <span className="num">{tr("Grand total")}</span>
          </li>
          {found.map((x) => (
            <li key={x.id}>
              <Link className="row row-quote" to={`/quotes/${x.id}`}>
                <span className="clip">{x.quote_number || tr("(none)")}</span>
                <span className="row-name">{x.customer_name || tr("No customer name")}</span>
                <span className="muted clip">{x.project_name}</span>
                <span className="muted">{fmtDay(x.quote_date)}</span>
                <span className="num">{fmtVnd(x.grand)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
