import { tr } from "./i18n";
import type { Language } from "./i18n";
import type {
  BackupInfo,
  Counts,
  DashboardData,
  Doc,
  FilledField,
  Param,
  PeriodKind,
  PreviewParagraph,
  Project,
  Quote,
  QuoteFields,
  QuoteSummary,
  SortBy,
  Stats,
  Status,
  Template,
  TemplateDetail,
} from "./types";

async function call(path: string, init?: RequestInit): Promise<Response> {
  const isForm = init?.body instanceof FormData; // the browser sets the multipart header itself
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: isForm ? undefined : { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    // nothing came back at all; with a file to send, the usual reason is that it can no longer be read
    throw new Error(
      init?.body instanceof Blob || isForm
        ? tr("The file could not be sent. Check that it is still there (for example, that the USB drive is plugged in) and choose it again.")
        : tr("WiWiPhotography did not answer. Close the app and open it again."),
    );
  }
  if (!res.ok) {
    let detail: unknown; // the server's words for what was wrong
    try {
      detail = (await res.json()).detail;
    } catch {
      /* it had none */
    }
    throw new Error(typeof detail === "string" && detail ? detail : tr("That did not work (error {code}).", { code: res.status }));
  }
  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await call(path, init);
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Hand a file to the browser's normal download. */
function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

/** Download a file made by the server under the name the server gave it. Returns that name. */
async function download(path: string, init?: RequestInit): Promise<string> {
  const res = await call(path, init);
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(res.headers.get("content-disposition") ?? "");
  const name = encoded ? decodeURIComponent(encoded[1]) : "download";
  saveBlob(await res.blob(), name);
  return name;
}

const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

export interface ProjectFields {
  name: string;
  description: string;
  status: Status;
  started_at: string;
  ended_at: string | null;
  service_type: string;
  invoice_number: string;
  first_payment_at: string | null;
  second_payment_at: string | null;
  contract_value: number;
  first_payment_amount: number;
  second_payment_amount: number;
}

export const documentFileUrl = (id: number) => `/api/documents/${id}/file`;

export const api = {
  language: () => request<{ language: Language }>("/language"),
  chooseLanguage: (language: Language) => request<{ language: Language }>("/language", json("PUT", { language })),

  dashboard: () => request<DashboardData>("/dashboard"),
  rescuedSeen: () => request<void>("/rescued/seen", { method: "POST" }),

  listProjects: (q = "", status?: Status, sort?: SortBy) => {
    const qs = new URLSearchParams();
    if (q) qs.set("q", q);
    if (status) qs.set("status", status);
    if (sort) qs.set("sort", sort);
    return request<Project[]>(`/projects?${qs}`);
  },
  serviceTypes: () => request<string[]>("/service-types"),
  getProject: (id: number) => request<Project>(`/projects/${id}`),
  createProject: (body: Partial<ProjectFields> & { name: string }) => request<Project>("/projects", json("POST", body)),
  updateProject: (id: number, body: Partial<ProjectFields>) => request<Project>(`/projects/${id}`, json("PATCH", body)),
  deleteProject: (id: number) => request<void>(`/projects/${id}`, { method: "DELETE" }),

  uploadDocument: (projectId: number, slot: number, file: File, docType = "") => {
    const form = new FormData();
    form.append("slot", String(slot));
    form.append("doc_type", docType);
    form.append("file", file);
    return request<Doc>(`/projects/${projectId}/documents`, { method: "POST", body: form });
  },
  updateDocument: (id: number, body: { title?: string; doc_type?: string }) =>
    request<Doc>(`/documents/${id}`, json("PATCH", body)),
  deleteDocument: (id: number) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  rescanDocument: (id: number) => request<Doc>(`/documents/${id}/rescan`, { method: "POST" }),
  documentText: (id: number) => request<{ text: string }>(`/documents/${id}/text`),

  listParams: (projectId: number) => request<Param[]>(`/projects/${projectId}/params`),
  createParam: (projectId: number, body: { key: string; value: string; document_id: number | null }) =>
    request<Param>(`/projects/${projectId}/params`, json("POST", body)),
  updateParam: (id: number, body: { key?: string; value?: string }) => request<Param>(`/params/${id}`, json("PATCH", body)),
  deleteParam: (id: number) => request<void>(`/params/${id}`, { method: "DELETE" }),

  listTemplates: () => request<Template[]>("/templates"),
  getTemplate: (id: number) => request<TemplateDetail>(`/templates/${id}`),
  createTemplate: (name: string, description: string, file: File) => {
    const form = new FormData();
    form.append("name", name);
    form.append("description", description);
    form.append("file", file);
    return request<TemplateDetail>("/templates", { method: "POST", body: form });
  },
  updateTemplate: (id: number, body: { name?: string; description?: string }) =>
    request<TemplateDetail>(`/templates/${id}`, json("PATCH", body)),
  deleteTemplate: (id: number) => request<void>(`/templates/${id}`, { method: "DELETE" }),
  templatePreview: (id: number) => request<PreviewParagraph[]>(`/templates/${id}/preview`),
  addTemplateField: (id: number, body: { name: string; p: number; start: number; end: number; scope: "all" | "one" }) =>
    request<TemplateDetail>(`/templates/${id}/fields`, json("POST", body)),
  renameTemplateField: (fieldId: number, name: string) =>
    request<TemplateDetail>(`/template-fields/${fieldId}`, json("PATCH", { name })),
  /** The names a field can have to be filled in from a project's details. */
  projectDetails: () => request<string[]>("/project-details"),
  fillFromProject: (id: number, projectId: number) => request<FilledField[]>(`/templates/${id}/fill?project_id=${projectId}`),
  deleteTemplateField: (fieldId: number) => request<TemplateDetail>(`/template-fields/${fieldId}`, { method: "DELETE" }),
  downloadGenerated: (id: number, values: Record<string, string>, filename: string) =>
    download(`/templates/${id}/generate`, json("POST", { values, filename })),

  stats: (kind: PeriodKind, year: number, index: number) =>
    request<Stats>(`/stats?kind=${kind}&year=${year}&index=${index}`),
  downloadStats: (kind: PeriodKind, year: number, index: number) =>
    download(`/stats/export?kind=${kind}&year=${year}&index=${index}`),

  listQuotes: () => request<QuoteSummary[]>("/quotes"),
  quoteDefaults: () => request<{ quote_number: string; notes: string; prepared_by: string }>("/quotes/defaults"),
  getQuote: (id: number) => request<Quote>(`/quotes/${id}`),
  createQuote: (body: QuoteFields) => request<Quote>("/quotes", json("POST", body)),
  updateQuote: (id: number, body: QuoteFields) => request<Quote>(`/quotes/${id}`, json("PUT", body)),
  deleteQuote: (id: number) => request<void>(`/quotes/${id}`, { method: "DELETE" }),
  downloadQuote: (id: number, format: "xlsx" | "pdf") => download(`/quotes/${id}/export?format=${format}`),
  projectFromQuote: (id: number) => request<Project>(`/quotes/${id}/project`, { method: "POST" }),

  backupInfo: () => request<BackupInfo>("/backup"),
  createBackup: () => request<{ file: string; size: number }>("/backup", { method: "POST" }),
  /** A plain link, not fetch: a large backup is written straight to disk instead of passing through memory. */
  saveBackup: (file: string) => {
    const a = document.createElement("a");
    a.href = `/api/backup/download/${encodeURIComponent(file)}`;
    a.download = file;
    document.body.appendChild(a);
    a.click();
    a.remove();
  },
  backupSaved: () => request<{ last_backup_at: string }>("/backup/saved", { method: "POST" }),
  checkBackup: (file: File) =>
    request<Counts & { token: string; created_at: string }>("/restore/check", {
      method: "POST",
      body: file,
      headers: { "Content-Type": "application/zip" },
    }),
  applyRestore: (token: string) => request<BackupInfo>("/restore/apply", json("POST", { token })),
  undoRestore: () => request<BackupInfo>("/restore/undo", { method: "POST" }),
};
