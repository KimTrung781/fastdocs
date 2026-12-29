export type Status = "started" | "first_payment_done" | "second_payment_done" | "service_done" | "ended";

export interface Doc {
  id: number;
  slot: number;
  title: string;
  doc_type: string;
  file_name: string;
  status: DocStatus;
  error: string;
  engine: string; // "docx" | "pdf-text" | "ocr"
  page_count: number;
  created_at: string;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  status: Status;
  started_at: string; // "YYYY-MM-DD"
  ended_at: string | null; // only while status is "ended"
  service_type: string;
  invoice_number: string;
  first_payment_at: string | null;
  second_payment_at: string | null;
  contract_value: number; // whole dong; 0 = not entered
  first_payment_amount: number;
  second_payment_amount: number;
  quote_id: number | null; // the quotation it was created from
  created_at: string;
  updated_at: string;
  documents: Doc[];
}

export interface DashboardData {
  counts: Record<Status, number>;
  total: number;
  recent: Project[];
  last_backup_at: string | null;
  rescued: { copy_of: string | null } | null; // the data file was damaged; the time of the copy that took its place
}

export const STATUSES: Status[] = ["started", "first_payment_done", "second_payment_done", "service_done", "ended"];

export const STATUS_LABEL: Record<Status, string> = {
  started: "Started",
  first_payment_done: "1st payment",
  second_payment_done: "2nd payment",
  service_done: "Service done",
  ended: "Ended",
};

export const DOC_SLOTS = 10;

/** Today as YYYY-MM-DD in the person's own time zone (what a date input expects). */
export const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

/** Show a plain calendar day (YYYY-MM-DD) without any time-zone shifting. */
export const fmtDay = (day: string | null) => {
  if (!day) return "";
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};

export const fmtDate = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

// ---- documents and parameters (steps 2 and 3) ----

export type DocStatus = "queued" | "processing" | "done" | "failed";
export type Tab = "details" | "documents" | "parameters";

export const DOC_STATUS_LABEL: Record<DocStatus, string> = {
  queued: "Waiting",
  processing: "Reading",
  done: "Ready",
  failed: "Failed",
};

export interface Param {
  id: number;
  project_id: number;
  document_id: number | null;
  key: string;
  value: string;
  confidence: number | null;
  page: number;
  origin: string; // "scan" | "manual"
  edited: boolean;
}

export const ACCEPT = ".pdf,.docx,.png,.jpg,.jpeg,.heic,.heif,.bmp,.tif,.tiff,.webp";
export const LOW_CONFIDENCE = 0.85;

/** Why a file cannot be used, or "" when it can. */
export const refusal = (name: string) => {
  if (ACCEPT.split(",").some((ext) => name.toLowerCase().endsWith(ext))) return "";
  if (/\.(doc|rtf|odt)$/i.test(name))
    return `"${name}" is an older kind of Word file. Open it in Word, choose Save As, pick Word document (.docx), and use that one.`;
  return `"${name}" is not a supported file. Use PDF, Word (.docx) or a picture.`;
};

// ---- templates (step 4) ----

export interface Spot {
  p: number; // paragraph index in the template document
  s: number;
  e: number;
}

export interface TemplateField {
  id: number;
  name: string;
  sample_value: string;
  spots: Spot[];
  position: number;
}

export interface Template {
  id: number;
  name: string;
  description: string;
  source_name: string;
  source_kind: "docx" | "pdf" | "image";
  field_count: number;
  created_at: string;
  updated_at: string;
}

export interface TemplateDetail extends Template {
  fields: TemplateField[];
}

export interface PreviewParagraph {
  index: number;
  text: string;
  in_table: boolean;
}

export const SOURCE_LABEL: Record<Template["source_kind"], string> = { docx: "Word", pdf: "PDF", image: "Image" };

// ---- statistics export ----

export type PeriodKind = "month" | "quarter";
export type SortBy = "service" | "started";

export interface EventCounts {
  started: number;
  first_payments: number;
  second_payments: number;
  ended: number;
}

export interface Stats {
  period: { kind: PeriodKind; year: number; index: number; label: string; start: string; end: string };
  totals: EventCounts & { projects: number };
  money: { received_first: number; received_second: number; received: number; contracted: number };
  payments_without_amount: number;
  owed: {
    total: number;
    without_value: number;
    amount_without_date: number;
    still_to_come: number; // payments dated after today
    projects: { id: number; name: string; service_type: string; contract_value: number; received: number; still_owed: number }[];
  };
  started_by_status: Record<Status, number>;
  by_service: (EventCounts & { service_type: string; received: number })[];
  projects: { id: number; name: string; service_type: string; status: Status; activity: string[] }[];
}

// ---- quotations ----

export interface QuoteItem {
  description: string;
  unit: string;
  qty: number;
  unit_price: number; // whole dong
}

export interface QuoteFields {
  customer_name: string;
  contact: string;
  customer_id: string;
  quote_number: string;
  quote_date: string;
  valid_date: string | null;
  project_name: string;
  service_type: string; // for the project made from it; not printed
  shooting_time: string;
  items: QuoteItem[];
  vat_rate: number;
  words_language: "vi" | "en";
  prepared_by: string;
  notes: string;
}

export interface Quote extends QuoteFields {
  id: number;
  amount: number;
  vat: number;
  grand: number;
  words: string;
  project_id: number | null; // the project created from it
  project_contract_value: number;
}

export interface QuoteSummary {
  id: number;
  quote_number: string;
  customer_name: string;
  project_name: string;
  quote_date: string;
  grand: number;
}

export const fmtVnd = (n: number) => `${n.toLocaleString("en-US")} VND`;

/**
 * Money boxes keep the typed text: digits only, shown with thousands separators. A pasted amount can end in cents
 * ("5,000,000.00" from a spreadsheet), which must not become two more digits. Three digits at the end are thousands.
 */
export const asAmount = (text: string, pasted = false, maxDigits = 12) =>
  (pasted ? text.replace(/[.,]\d{1,2}(?=\D*$)/, "") : text)
    .replace(/\D/g, "")
    .replace(/^0+(?=\d)/, "")
    .slice(0, maxDigits)
    .replace(/\B(?=(\d{3})+(?!\d))/g, ",");
export const amountOf = (text: string) => Number(text.replace(/\D/g, "") || 0);
/** How a stored amount appears in its box (empty when not entered). */
export const amountText = (n: number) => (n ? asAmount(String(n)) : "");

/** Same sums as the server (whole dong, halves rounded up), worked out in integers so they always agree. */
export const lineTotal = (i: { qty: number; unit_price: number }) =>
  Math.floor((Math.round(i.qty * 100) * i.unit_price + 50) / 100);
export const vatOf = (amount: number, rate: number) => Math.floor((amount * Math.round(rate * 100) + 5000) / 10000);

// ---- backup and restore ----

export interface Counts {
  projects: number;
  documents: number;
  templates: number;
  quotes: number;
}

export interface BackupInfo extends Counts {
  size: number; // bytes
  last_backup_at: string | null;
  previous: (Counts & { saved_at: string | null }) | null; // what the last restore replaced
}

const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
export const countsText = (c: Counts) =>
  `${many(c.projects, "project")}, ${many(c.documents, "document")}, ${many(c.templates, "template")} and ${many(c.quotes, "quotation")}`;

export const fmtBytes = (n: number) =>
  n >= 1024 * 1024 * 1024
    ? `${(n / 1024 ** 3).toFixed(1)} GB`
    : n >= 1024 * 1024
      ? `${(n / 1024 ** 2).toFixed(1)} MB`
      : `${Math.max(1, Math.round(n / 1024))} KB`;

export const fmtDateTime = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "an unknown date"
    : d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
};
