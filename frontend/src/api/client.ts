/**
 * Fetch wrapper for the TextraDoc API.
 *
 * - Auth uses the httpOnly cookies set by /auth/login, so requests send credentials.
 * - State-changing requests echo the readable CSRF cookie in X-CSRF-Token.
 * - A 401 triggers one refresh (shared by concurrent requests), then a single retry.
 * - Errors are thrown as ApiError carrying the backend's error envelope.
 */
import type { ApiErrorBody } from "@/types/api";

export const API_BASE = `${(import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "")}/api/v1`;
const CSRF_COOKIE = "documind_csrf";
const CSRF_HEADER = "X-CSRF-Token";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

/** Headers every state-changing request needs. */
export function csrfHeaders(): Record<string, string> {
  const token = readCookie(CSRF_COOKIE);
  return token ? { [CSRF_HEADER]: token } : {};
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as Partial<ApiErrorBody>;
    if (body.error) {
      return new ApiError(response.status, body.error.code, body.error.message, body.error.details);
    }
  } catch {
    // not JSON
  }
  return new ApiError(response.status, "http_error", response.statusText || "Request failed");
}

let refreshing: Promise<boolean> | null = null;
let onSessionExpired: (() => void) | null = null;

/** Called when the session cannot be refreshed (the app then shows the login page). */
export function setSessionExpiredHandler(handler: () => void): void {
  onSessionExpired = handler;
}

/** Rotate the refresh cookie. Concurrent callers share one request. */
export function refreshSession(): Promise<boolean> {
  // No CSRF cookie means there is no session to refresh (signed out).
  if (!readCookie(CSRF_COOKIE)) return Promise.resolve(false);
  refreshing ??= fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    credentials: "include",
    headers: csrfHeaders(),
  })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

const NO_REFRESH = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"];

/** fetch() against the API with cookies, CSRF and refresh-on-401. Returns the raw response. */
export async function apiFetch(path: string, init: RequestInit = {}, retry = true): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (!SAFE_METHODS.has(method)) {
    for (const [k, v] of Object.entries(csrfHeaders())) headers.set(k, v);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, method, headers, credentials: "include" });
  if (response.status === 401 && retry && !NO_REFRESH.some((p) => path.startsWith(p))) {
    if (await refreshSession()) return apiFetch(path, init, false);
    onSessionExpired?.();
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

/** JSON request helper. ``body`` objects are serialised. */
export async function api<T>(
  path: string,
  options: Omit<RequestInit, "body"> & { body?: unknown } = {},
): Promise<T> {
  const { body, ...init } = options;
  const response = await apiFetch(path, {
    ...init,
    body: body === undefined || body instanceof FormData ? (body as BodyInit | undefined) : JSON.stringify(body),
  });
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Best-effort human message for any thrown error. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "validation_error" && Array.isArray(error.details)) {
      const first = error.details[0] as { msg?: string; loc?: unknown[] } | undefined;
      if (first?.msg) return first.msg.replace(/^Value error, /, "");
    }
    return error.message;
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}
