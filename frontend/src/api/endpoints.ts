/** Typed API calls, grouped by resource. */
import { api, apiFetch, API_BASE, csrfHeaders, refreshSession } from "@/api/client";
import type {
  AttemptResult,
  DocumentItem,
  DocumentStatus,
  FeedbackItem,
  FileType,
  FlashcardReview,
  InsightKind,
  InsightList,
  Invitation,
  InvitationPreview,
  InviteResult,
  Member,
  Message,
  Note,
  Page,
  PracticeTest,
  PracticeTestCreate,
  PracticeTestSummary,
  ProgressOverview,
  Role,
  SearchFilters,
  Thread,
  TokenResponse,
  Transcript,
  UploadResult,
  User,
  Workspace,
} from "@/types/api";

export const authApi = {
  me: () => api<User>("/auth/me"),
  login: (email: string, password: string) =>
    api<TokenResponse>("/auth/login", { method: "POST", body: { email, password } }),
  register: (full_name: string, email: string, password: string) =>
    api<User>("/auth/register", { method: "POST", body: { full_name, email, password } }),
  logout: () => api<void>("/auth/logout", { method: "POST" }),
  updateMe: (patch: { full_name?: string }) =>
    api<User>("/auth/me", { method: "PATCH", body: patch }),
  requestReset: (email: string) =>
    api<{ message: string }>("/auth/password-reset/request", { method: "POST", body: { email } }),
  confirmReset: (token: string, new_password: string) =>
    api<{ message: string }>("/auth/password-reset/confirm", {
      method: "POST",
      body: { token, new_password },
    }),
};

export const workspaceApi = {
  list: () => api<Workspace[]>("/workspaces"),
  create: (name: string, description?: string) =>
    api<Workspace>("/workspaces", { method: "POST", body: { name, description: description || null } }),
  update: (ws: string, patch: { name?: string; description?: string }) =>
    api<Workspace>(`/workspaces/${ws}`, { method: "PATCH", body: patch }),
  remove: (ws: string) => api<void>(`/workspaces/${ws}`, { method: "DELETE" }),
  members: (ws: string) => api<Member[]>(`/workspaces/${ws}/members`),
  changeRole: (ws: string, userId: string, role: Role) =>
    api<Member>(`/workspaces/${ws}/members/${userId}`, { method: "PATCH", body: { role } }),
  removeMember: (ws: string, userId: string) =>
    api<void>(`/workspaces/${ws}/members/${userId}`, { method: "DELETE" }),
  invite: (ws: string, email: string, role: Role) =>
    api<InviteResult>(`/workspaces/${ws}/invitations`, { method: "POST", body: { email, role } }),
  invitations: (ws: string) => api<Invitation[]>(`/workspaces/${ws}/invitations`),
  revokeInvitation: (ws: string, id: string) =>
    api<void>(`/workspaces/${ws}/invitations/${id}`, { method: "DELETE" }),
};

export const invitationApi = {
  preview: (token: string) => api<InvitationPreview>(`/invitations/preview${query({ token })}`),
  accept: (token: string) => api<Workspace>("/invitations/accept", { method: "POST", body: { token } }),
};

export const notesApi = {
  list: (ws: string, q = "", limit = 20, offset = 0) =>
    api<Page<Note>>(`/workspaces/${ws}/notes${query({ q, limit, offset })}`),
  pin: (ws: string, threadId: string, messageId: string, note?: string) =>
    api<Note>(`/workspaces/${ws}/notes`, {
      method: "POST",
      body: { thread_id: threadId, message_id: messageId, note: note || null },
    }),
  update: (ws: string, id: string, note: string) =>
    api<Note>(`/workspaces/${ws}/notes/${id}`, { method: "PATCH", body: { note: note || null } }),
  remove: (ws: string, id: string) => api<void>(`/workspaces/${ws}/notes/${id}`, { method: "DELETE" }),
};

/** The file name in a Content-Disposition header; the RFC 5987 ``filename*`` form wins. */
export function filenameFromDisposition(disposition: string | null, fallback: string): string {
  const header = disposition ?? "";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      // Malformed escape: fall through to the plain name.
    }
  }
  return /filename="?([^";]+)"?/i.exec(header)?.[1] ?? fallback;
}

/** Save a response body as a file, using the server's Content-Disposition name. */
export async function saveDownload(response: Response, fallback: string): Promise<void> {
  const name = filenameFromDisposition(response.headers.get("Content-Disposition"), fallback);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export interface DocumentQuery {
  status?: DocumentStatus | "";
  file_type?: FileType | "";
  q?: string;
  limit?: number;
  offset?: number;
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const documentApi = {
  list: (ws: string, params: DocumentQuery = {}) =>
    api<Page<DocumentItem>>(`/workspaces/${ws}/documents${query({ ...params })}`),
  get: (ws: string, id: string) => api<DocumentItem>(`/workspaces/${ws}/documents/${id}`),
  importUrl: (ws: string, url: string) =>
    api<UploadResult>(`/workspaces/${ws}/documents/url`, { method: "POST", body: { url } }),
  reprocess: (ws: string, id: string) =>
    api<DocumentItem>(`/workspaces/${ws}/documents/${id}/reprocess`, { method: "POST" }),
  remove: (ws: string, id: string) => api<void>(`/workspaces/${ws}/documents/${id}`, { method: "DELETE" }),
  fileUrl: (ws: string, id: string) => `${API_BASE}/workspaces/${ws}/documents/${id}/file`,
  eventsUrl: (ws: string) => `${API_BASE}/workspaces/${ws}/documents/events`,
  fileText: async (ws: string, id: string) =>
    (await apiFetch(`/workspaces/${ws}/documents/${id}/file`)).text(),

  /** Multipart upload with progress (fetch cannot report upload progress). */
  upload(ws: string, files: File[], onProgress: (fraction: number) => void): Promise<UploadResult[]> {
    const send = (retry: boolean): Promise<UploadResult[]> =>
      new Promise((resolve, reject) => {
        const form = new FormData();
        for (const file of files) form.append("files", file, file.name);
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${API_BASE}/workspaces/${ws}/documents`);
        xhr.withCredentials = true;
        for (const [k, v] of Object.entries(csrfHeaders())) xhr.setRequestHeader(k, v);
        xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
        xhr.onerror = () => reject(new Error("Network error while uploading."));
        xhr.onload = async () => {
          if (xhr.status === 401 && retry && (await refreshSession())) {
            send(false).then(resolve, reject);
            return;
          }
          let body: unknown = null;
          try {
            body = JSON.parse(xhr.responseText);
          } catch {
            // ignore
          }
          if (xhr.status >= 200 && xhr.status < 300) resolve(body as UploadResult[]);
          else {
            const { ApiError } = await import("@/api/client");
            const err = (body as { error?: { code: string; message: string } } | null)?.error;
            reject(new ApiError(xhr.status, err?.code ?? "http_error", err?.message ?? "Upload failed."));
          }
        };
        xhr.send(form);
      });
    return send(true);
  },
};

export const chatApi = {
  listThreads: (ws: string, q = "", limit = 50) =>
    api<Page<Thread>>(`/workspaces/${ws}/threads${query({ q, limit })}`),
  getThread: (ws: string, id: string) => api<Thread>(`/workspaces/${ws}/threads/${id}`),
  createThread: (ws: string, title?: string) =>
    api<Thread>(`/workspaces/${ws}/threads`, { method: "POST", body: title ? { title } : {} }),
  renameThread: (ws: string, id: string, title: string) =>
    api<Thread>(`/workspaces/${ws}/threads/${id}`, { method: "PATCH", body: { title } }),
  deleteThread: (ws: string, id: string) =>
    api<void>(`/workspaces/${ws}/threads/${id}`, { method: "DELETE" }),
  messages: (ws: string, id: string) =>
    api<Page<Message>>(`/workspaces/${ws}/threads/${id}/messages?limit=200`),
  setFeedback: (ws: string, thread: string, message: string, rating: 1 | -1, comment?: string) =>
    api<FeedbackItem>(`/workspaces/${ws}/threads/${thread}/messages/${message}/feedback`, {
      method: "PUT",
      body: { rating, comment: comment || null },
    }),
  clearFeedback: (ws: string, thread: string, message: string) =>
    api<void>(`/workspaces/${ws}/threads/${thread}/messages/${message}/feedback`, { method: "DELETE" }),
  exportMarkdown: async (ws: string, thread: string) =>
    saveDownload(await apiFetch(`/workspaces/${ws}/threads/${thread}/export`), "chat.md"),
  /** Starts the answer stream; the caller reads it with readSSE(). */
  ask: (
    ws: string,
    id: string,
    question: string,
    filters: SearchFilters,
    signal?: AbortSignal,
  ) =>
    apiFetch(`/workspaces/${ws}/threads/${id}/ask`, {
      method: "POST",
      body: JSON.stringify({ question, filters }),
      headers: { Accept: "text/event-stream" },
      signal,
    }),
};

export const insightApi = {
  list: (ws: string, doc: string) =>
    api<InsightList>(`/workspaces/${ws}/documents/${doc}/insights`),
  generate: (ws: string, doc: string, kind: InsightKind) =>
    api<InsightList>(`/workspaces/${ws}/documents/${doc}/insights/${kind}`, { method: "POST" }),
};

export const studyApi = {
  createTest: (ws: string, body: PracticeTestCreate) =>
    api<PracticeTest>(`/workspaces/${ws}/practice-tests`, { method: "POST", body }),
  tests: (ws: string) => api<PracticeTestSummary[]>(`/workspaces/${ws}/practice-tests`),
  test: (ws: string, id: string) => api<PracticeTest>(`/workspaces/${ws}/practice-tests/${id}`),
  deleteTest: (ws: string, id: string) =>
    api<void>(`/workspaces/${ws}/practice-tests/${id}`, { method: "DELETE" }),
  submit: (ws: string, id: string, answers: (number | null)[], duration_seconds: number) =>
    api<AttemptResult>(`/workspaces/${ws}/practice-tests/${id}/attempts`, {
      method: "POST",
      body: { answers, duration_seconds },
    }),
  attempt: (ws: string, id: string, attemptId: string) =>
    api<AttemptResult>(`/workspaces/${ws}/practice-tests/${id}/attempts/${attemptId}`),
  cardReviews: (ws: string, doc: string) =>
    api<FlashcardReview[]>(`/workspaces/${ws}/documents/${doc}/flashcard-reviews`),
  reviewCard: (ws: string, doc: string, front: string, known: boolean) =>
    api<void>(`/workspaces/${ws}/documents/${doc}/flashcard-reviews`, {
      method: "PUT",
      body: { front, known },
    }),
  progress: (ws: string) => api<ProgressOverview>(`/workspaces/${ws}/progress`),
};

export const voiceApi = {
  transcribe: (audio: Blob) => {
    const form = new FormData();
    const ext = audio.type.includes("ogg") ? "ogg" : audio.type.includes("mp4") ? "m4a" : "webm";
    form.append("audio", audio, `recording.${ext}`);
    return api<Transcript>("/voice/transcribe", { method: "POST", body: form });
  },
};

