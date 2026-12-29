import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { fmtDay, fmtVnd } from "../types";
import type { QuoteSummary } from "../types";

export default function Quotes() {
  const [quotes, setQuotes] = useState<QuoteSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.listQuotes().then(setQuotes).catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="page">
      <div className="page-head">
        <h1>Quotations</h1>
        <Link className="btn btn-primary" to="/quotes/new">
          New quotation
        </Link>
      </div>
      {error && (
        <p className="error" role="alert">
          Couldn't load quotations: {error}
        </p>
      )}
      {!quotes && !error && <p className="muted">Loading…</p>}
      {quotes && quotes.length === 0 && (
        <div className="empty">
          <p>No quotations yet.</p>
          <p className="muted">Enter prices and quantities; the totals, VAT and amount in words are filled in for you.</p>
          <Link className="btn btn-primary" to="/quotes/new">
            Create your first quotation
          </Link>
        </div>
      )}
      {quotes && quotes.length > 0 && (
        <ul className="list">
          <li className="row row-quote row-th" aria-hidden>
            <span>Number</span>
            <span>Customer</span>
            <span>Project</span>
            <span>Date</span>
            <span className="num">Grand total</span>
          </li>
          {quotes.map((q) => (
            <li key={q.id}>
              <Link className="row row-quote" to={`/quotes/${q.id}`}>
                <span className="clip">{q.quote_number || "(none)"}</span>
                <span className="row-name">{q.customer_name || "No customer name"}</span>
                <span className="muted clip">{q.project_name}</span>
                <span className="muted">{fmtDay(q.quote_date)}</span>
                <span className="num">{fmtVnd(q.grand)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
