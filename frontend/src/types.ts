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
  created_at: string;
  updated_at: string;
  documents: Doc[];
}

export interface DashboardData {
  counts: Record<Status, number>;
  total: number;
  recent: Project[];
}

export const STATUSES: Status[] = ["started", "first_payment_done", "second_payment_done", "service_done", "ended"];

export const STATUS_LABEL: Record<Status, string> = {
  started: "Started",
  first_payment_done: "First payment done",
  second_payment_done: "Second payment done",
  service_done: "Service done",
  ended: "Ended",
};

export const DOC_SLOTS = 4;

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

export const ACCEPT = ".pdf,.docx,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp";
export const LOW_CONFIDENCE = 0.85;

export const hasAllowedExtension = (name: string) =>
  ACCEPT.split(",").some((ext) => name.toLowerCase().endsWith(ext));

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
