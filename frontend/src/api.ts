import type { DashboardData, Doc, Param, PreviewParagraph, Project, Status, Template, TemplateDetail } from "./types";

async function call(path: string, init?: RequestInit): Promise<Response> {
  const isForm = init?.body instanceof FormData; // the browser sets the multipart header itself
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: isForm ? undefined : { "Content-Type": "application/json" },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* keep statusText */
    }
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await call(path, init);
  return res.status === 204 ? (undefined as T) : res.json();
}

const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

export interface ProjectFields {
  name: string;
  description: string;
  status: Status;
  started_at: string;
  ended_at: string | null;
}

export const documentFileUrl = (id: number) => `/api/documents/${id}/file`;

export const api = {
  dashboard: () => request<DashboardData>("/dashboard"),

  listProjects: (q = "", status?: Status) => {
    const qs = new URLSearchParams();
    if (q) qs.set("q", q);
    if (status) qs.set("status", status);
    return request<Project[]>(`/projects?${qs}`);
  },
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
  deleteTemplateField: (fieldId: number) => request<TemplateDetail>(`/template-fields/${fieldId}`, { method: "DELETE" }),
  generate: async (id: number, values: Record<string, string>, filename: string): Promise<Blob> =>
    (await call(`/templates/${id}/generate`, json("POST", { values, filename }))).blob(),
};
