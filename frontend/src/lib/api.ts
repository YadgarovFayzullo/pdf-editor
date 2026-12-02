export type PageKind = "text" | "scan" | "empty";

export type SpanInfo = {
  id: string;
  bbox: [number, number, number, number];
  origin: [number, number];
  text: string;
  font: string;
  size: number;
  color: number;
  flags: number;
  readable: boolean;
  horizontal: boolean;
};

export type PageLayout = {
  index: number;
  width: number;
  height: number;
  kind: PageKind;
  spans: SpanInfo[];
};

export type DocumentInfo = {
  id: string;
  filename: string;
  page_count: number;
  page_kinds: PageKind[];
  revision: number;
  can_undo?: boolean;
  can_redo?: boolean;
};

export type DocumentListItem = {
  id: string;
  filename: string;
  page_count: number;
  created_at: string;
  last_opened_at: string | null;
};

export type EditResult = { revision: number; font_replaced: boolean; scale: number };
export type HistoryState = { revision: number; can_undo: boolean; can_redo: boolean };
export type Me = {
  id: number;
  email: string;
  role: "admin" | "user";
  org: { name: string; max_file_mb: number; max_pages: number };
};

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(status: number, code?: string) {
    super(code ?? `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

const BASE = "/api";

async function request(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(BASE + path, init);
  if (!res.ok) {
    let code: string | undefined;
    try {
      const body = await res.json();
      const detail = body?.detail;
      if (detail && typeof detail === "object" && !Array.isArray(detail) && typeof detail.code === "string") {
        code = detail.code;
      }
    } catch {
      // тело не JSON — оставляем только статус
    }
    throw new ApiError(res.status, code);
  }
  return res;
}

function json(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

export async function login(email: string, password: string): Promise<void> {
  await request("/auth/login", json("POST", { email, password }));
}

export async function logout(): Promise<void> {
  await request("/auth/logout", json("POST"));
}

export async function me(): Promise<Me> {
  return (await request("/auth/me")).json();
}

export async function checkInvite(token: string): Promise<boolean> {
  const r = await (await request(`/invites/${encodeURIComponent(token)}`)).json();
  return r.valid === true;
}

export async function acceptInvite(token: string, email: string, password: string): Promise<void> {
  await request(`/invites/${encodeURIComponent(token)}/accept`, json("POST", { email, password }));
}

export async function createInvite(role: "admin" | "user"): Promise<{ url: string }> {
  return (await request("/invites", json("POST", { role }))).json();
}

export async function listDocuments(): Promise<DocumentListItem[]> {
  return (await request("/documents")).json();
}

export async function uploadDocument(file: File, password?: string): Promise<DocumentInfo> {
  const form = new FormData();
  form.append("file", file);
  if (password) form.append("password", password);
  return (await request("/documents", { method: "POST", body: form })).json();
}

export async function getDocument(id: string): Promise<DocumentInfo> {
  return (await request(`/documents/${id}`)).json();
}

export async function deleteDocument(id: string): Promise<void> {
  await request(`/documents/${id}`, json("DELETE"));
}

export async function getLayout(id: string, page: number, signal?: AbortSignal): Promise<PageLayout> {
  return (await request(`/documents/${id}/pages/${page}/layout`, { signal })).json();
}

export function pageImageUrl(id: string, page: number, scale: number, revision: number): string {
  return `${BASE}/documents/${id}/pages/${page}/image?scale=${scale}&v=${revision}`;
}

export async function applyEdit(
  id: string,
  page: number,
  span: SpanInfo,
  newText: string,
  revision: number,
): Promise<EditResult> {
  const body = { page, span, new_text: newText, revision };
  return (await request(`/documents/${id}/edits`, json("POST", body))).json();
}

// revision — ревизия, которую видит вкладка: устаревшая получит 409 conflict.
export async function undo(id: string, revision: number): Promise<HistoryState> {
  return (await request(`/documents/${id}/undo`, json("POST", { revision }))).json();
}

export async function redo(id: string, revision: number): Promise<HistoryState> {
  return (await request(`/documents/${id}/redo`, json("POST", { revision }))).json();
}

export function downloadUrl(id: string): string {
  return `${BASE}/documents/${id}/download`;
}
