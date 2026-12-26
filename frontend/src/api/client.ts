import type { ContextIntelligenceSettings, ContextSettingsResponse, MemoryKind, Mode, ModelConfiguration, ModelRole, RuntimeHealth, SessionContext, SessionDetail, SessionHistoryCursor, SessionSummary, StreamEvent, SystemSnapshot } from "./types";
import { getContextMesh } from "../features/context-mesh/api/contextMeshApi";
import { parseNdjsonChunk } from "./stream";

const API_BASE = (import.meta.env.VITE_CODEMESH_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}/api/v1${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(await failureText(response, "Request failed"));
  return (await response.json()) as T;
}

/** The backend's own explanation; a validation error (422) arrives as a list of field problems. */
async function failureText(response: Response, fallback: string): Promise<string> {
  const generic = `${fallback} (${response.status})`;
  try {
    const { detail } = (await response.json()) as { detail?: unknown };
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail)) {
      const problems = detail.map((item) => (item as { msg?: unknown } | null)?.msg).filter((text): text is string => typeof text === "string");
      if (problems.length > 0) return problems.join(" ");
    }
  } catch {
    // Not JSON (for example a proxy error page); the generic text is all there is.
  }
  return generic;
}

/** `/health` answers 503 with the same body when the database is down, so read the body either way. */
async function health(): Promise<RuntimeHealth> {
  const response = await fetch(`${API_BASE}/api/v1/health`);
  const payload = (await response.json()) as Partial<RuntimeHealth>;
  if (payload.backend !== "up" || !payload.models) throw new Error(`Health check failed (${response.status})`);
  return payload as RuntimeHealth;
}

export const api = {
  listSessions: () => request<SessionSummary[]>("/sessions"),
  getSession: (id: string, cursor?: SessionHistoryCursor) => {
    const query = new URLSearchParams({ limit: "100" });
    if (cursor) {
      query.set("before_created_at", cursor.beforeCreatedAt);
      query.set("before_id", String(cursor.beforeId));
    }
    return request<SessionDetail>(`/sessions/${id}?${query.toString()}`);
  },
  createSession: (preferredMode: Mode = "auto", title = "New chat") =>
    request<SessionSummary>("/sessions", {
      method: "POST",
      body: JSON.stringify({ preferred_mode: preferredMode, title }),
    }),
  deleteSession: (id: string) => request<{ deleted: boolean }>(`/sessions/${id}`, { method: "DELETE" }),
  health,
  system: () => request<SystemSnapshot>("/system"),
  listModels: () => request<ModelConfiguration>("/models"),
  assignModel: (role: ModelRole, model: string) =>
    request<ModelConfiguration>(`/models/${role}`, {
      method: "PUT",
      body: JSON.stringify({ model }),
    }),
  resetModels: () => request<ModelConfiguration>("/models/reset", { method: "POST" }),
  getSessionContext: (id: string) => request<SessionContext>(`/sessions/${id}/context`),
  // Each change to the memory answers with the whole updated context.
  addNote: (id: string, category: MemoryKind, text: string) =>
    request<SessionContext>(`/sessions/${id}/context/memory`, { method: "POST", body: JSON.stringify({ category, text }) }),
  editNote: (id: string, noteId: string, text: string) =>
    request<SessionContext>(`/sessions/${id}/context/memory/${encodeURIComponent(noteId)}`, { method: "PATCH", body: JSON.stringify({ text }) }),
  deleteNote: (id: string, noteId: string) =>
    request<SessionContext>(`/sessions/${id}/context/memory/${encodeURIComponent(noteId)}`, { method: "DELETE" }),
  setGoal: (id: string, goal: string | null) =>
    request<SessionContext>(`/sessions/${id}/context/goal`, { method: "PUT", body: JSON.stringify({ goal }) }),
  deleteTopic: (id: string, name: string) =>
    request<SessionContext>(`/sessions/${id}/context/topics?${new URLSearchParams({ name }).toString()}`, { method: "DELETE" }),
  rebuildContext: (id: string) => request<SessionContext>(`/sessions/${id}/context/rebuild`, { method: "POST" }),
  getContextSettings: () => request<ContextSettingsResponse>("/settings/context"),
  updateContextSettings: (patch: Partial<ContextIntelligenceSettings>) =>
    request<ContextSettingsResponse>("/settings/context", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  resetContextSettings: () => request<ContextSettingsResponse>("/settings/context/reset", { method: "POST" }),
  getContextMesh,
};

export async function streamChat(
  input: { message: string; mode: Mode; sessionId?: string; regenerate?: boolean },
  signal: AbortSignal,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  const response = await fetch(`${API_BASE}/api/v1/chat/stream`, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: input.message, mode: input.mode, session_id: input.sessionId, regenerate: input.regenerate ?? false }),
  });
  if (!response.ok) throw new Error(await failureText(response, "Chat request failed"));
  if (!response.body) throw new Error("The local stream was empty.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let remainder = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const parsed = parseNdjsonChunk(decoder.decode(value, { stream: true }), remainder);
      remainder = parsed.remainder;
      parsed.events.forEach(onEvent);
    }
    const final = parseNdjsonChunk(decoder.decode(), remainder);
    final.events.forEach(onEvent);
  } finally {
    reader.releaseLock();
  }
}
