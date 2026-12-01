// Typed client for the MineSage AI FastAPI backend. All data shown in the UI comes from here.
import type * as T from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "minesage.token";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export const tokenStore = {
  get: () => (typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY)),
  set: (t: string) => window.localStorage.setItem(TOKEN_KEY, t),
  clear: () => window.localStorage.removeItem(TOKEN_KEY),
};

async function request<R>(path: string, init: RequestInit = {}): Promise<R> {
  const headers = new Headers(init.headers);
  const token = tokenStore.get();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, `Cannot reach the MineSage API at ${API_URL}. Is the backend running?`);
  }
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/login")) {
    tokenStore.clear();
    // Outside React: a hard redirect is intended when the session expires.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    if (!window.location.pathname.startsWith("/login")) window.location.href = "/login";
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {}
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as R;
  return res.json() as Promise<R>;
}

const json = (body: unknown) => JSON.stringify(body);

/** Upload with progress (fetch has no upload progress events). */
export function uploadWithProgress<R>(path: string, form: FormData, onProgress: (pct: number) => void): Promise<R> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/api${path}`);
    const token = tokenStore.get();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let body: { detail?: unknown } = {};
      try {
        body = JSON.parse(xhr.responseText);
      } catch {}
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as R);
      else reject(new ApiError(xhr.status, typeof body.detail === "string" ? body.detail : xhr.statusText || "Upload failed"));
    };
    xhr.onerror = () => reject(new ApiError(0, "Network error during upload"));
    xhr.send(form);
  });
}

export async function download(path: string, filename: string) {
  const token = tokenStore.get();
  const res = await fetch(`${API_URL}/api${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export const api = {
  // auth
  login: (email: string, password: string) => request<T.TokenOut>("/auth/login", { method: "POST", body: json({ email, password }) }),
  register: (email: string, password: string, full_name: string) =>
    request<T.TokenOut>("/auth/register", { method: "POST", body: json({ email, password, full_name }) }),
  me: () => request<T.User>("/auth/me"),

  // dashboard
  summary: () => request<T.DashboardSummary>("/dashboard/summary"),
  systemStatus: () => request<T.SystemStatus>("/system/status"),

  // projects
  projects: () => request<T.Project[]>("/projects"),
  project: (id: string) => request<T.Project>(`/projects/${id}`),
  createProject: (name: string, description: string) => request<T.Project>("/projects", { method: "POST", body: json({ name, description }) }),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: "DELETE" }),

  // mining plans
  plans: (projectId: string) => request<T.MiningPlan[]>(`/projects/${projectId}/plans`),
  plan: (id: string) => request<T.MiningPlan>(`/plans/${id}`),
  uploadPlan: (projectId: string, file: File, onProgress: (p: number) => void) => {
    const f = new FormData();
    f.append("file", file);
    f.append("name", file.name.replace(/\.(pdf|docx)$/i, ""));
    return uploadWithProgress<T.MiningPlan>(`/projects/${projectId}/plans`, f, onProgress);
  },
  deletePlan: (id: string) => request<void>(`/plans/${id}`, { method: "DELETE" }),
  reprocessPlan: (id: string) => request<T.MiningPlan>(`/plans/${id}/reprocess`, { method: "POST" }),
  planPages: (id: string, page?: number) => request<T.Page[]>(`/plans/${id}/pages${page ? `?page=${page}` : ""}`),

  // regulations
  parameters: () => request<T.Parameter[]>("/regulations/parameters"),
  knowledgeBases: () => request<T.KnowledgeBase[]>("/regulations/knowledge-bases"),
  createKnowledgeBase: (body: { name: string; description: string; jurisdiction: string; is_test: boolean }) =>
    request<T.KnowledgeBase>("/regulations/knowledge-bases", { method: "POST", body: json(body) }),
  regDocuments: (kbId: string) => request<T.RegulatoryDocument[]>(`/regulations/knowledge-bases/${kbId}/documents`),
  uploadRegDocument: (kbId: string, form: FormData, onProgress: (p: number) => void) =>
    uploadWithProgress<T.RegulatoryDocument>(`/regulations/knowledge-bases/${kbId}/documents`, form, onProgress),
  updateRegDocument: (id: string, body: Partial<T.RegulatoryDocument>) =>
    request<T.RegulatoryDocument>(`/regulations/documents/${id}`, { method: "PATCH", body: json(body) }),
  reextract: (id: string) => request<T.RegulatoryDocument>(`/regulations/documents/${id}/reextract`, { method: "POST" }),
  deleteRegDocument: (id: string) => request<void>(`/regulations/documents/${id}`, { method: "DELETE" }),
  regPages: (id: string, page?: number) => request<T.Page[]>(`/regulations/documents/${id}/pages${page ? `?page=${page}` : ""}`),
  provisions: (kbId: string, params: Record<string, string> = {}) =>
    request<T.Provision[]>(`/regulations/knowledge-bases/${kbId}/provisions?${new URLSearchParams(params)}`),
  updateProvision: (id: string, body: T.ProvisionWrite) => request<T.Provision>(`/regulations/provisions/${id}`, { method: "PUT", body: json(body) }),
  createProvision: (kbId: string, body: T.ProvisionWrite & { document_id: string }) =>
    request<T.Provision>(`/regulations/knowledge-bases/${kbId}/provisions`, { method: "POST", body: json(body) }),
  approveProvision: (id: string, notes = "") => request<T.Provision>(`/regulations/provisions/${id}/approve`, { method: "POST", body: json({ notes }) }),
  rejectProvision: (id: string, notes = "") => request<T.Provision>(`/regulations/provisions/${id}/reject`, { method: "POST", body: json({ notes }) }),

  // evaluations
  evaluations: (projectId?: string) => request<T.Evaluation[]>(`/evaluations${projectId ? `?project_id=${projectId}` : ""}`),
  evaluation: (id: string) => request<T.Evaluation>(`/evaluations/${id}`),
  createEvaluation: (body: T.EvaluationCreate) => request<T.Evaluation>("/evaluations", { method: "POST", body: json(body) }),
  results: (id: string) => request<T.Results>(`/evaluations/${id}/results`),
  agents: (id: string) => request<T.AgentExecution[]>(`/evaluations/${id}/agents`),
  agentExecution: (runId: string, exId: string) => request<T.AgentExecution>(`/evaluations/${runId}/agents/${exId}`),
  events: (id: string, after = 0) => request<T.WorkflowEvent[]>(`/evaluations/${id}/events/history?after=${after}`),
  resume: (id: string) => request<T.Evaluation>(`/evaluations/${id}/resume`, { method: "POST" }),
  deleteEvaluation: (id: string) => request<void>(`/evaluations/${id}`, { method: "DELETE" }),
  generateReport: (id: string) => request<T.ReportMeta>(`/evaluations/${id}/report`, { method: "POST" }),
  reports: (id: string) => request<T.ReportMeta[]>(`/evaluations/${id}/reports`),
};

export function eventStreamUrl(runId: string, after: number) {
  return `${API_URL}/api/evaluations/${runId}/events?after=${after}&access_token=${encodeURIComponent(tokenStore.get() ?? "")}`;
}
