import type { ErrorBody, JsonValue, SessionInfo } from "@/types/api";

const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId: string | null = null,
    readonly details: JsonValue = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type QueryValue = string | number | boolean | null | undefined;
export type Query = Record<string, QueryValue | readonly string[]>;

interface RequestOptions {
  query?: Query;
  /** FormData is sent as multipart, everything else as JSON. */
  body?: unknown;
  signal?: AbortSignal;
}

let csrfToken: string | null = null;

/** Kept in memory only; /auth/login and /auth/me return it. */
export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

function buildUrl(path: string, query: Query = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === "") continue;
    if (typeof value === "object") value.forEach((item) => params.append(key, item));
    else params.set(key, String(value));
  }
  const search = params.toString();
  return `${API_BASE}${path}${search ? `?${search}` : ""}`;
}

function isErrorResponse(value: unknown): value is { error: ErrorBody } {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const { error } = value;
  return typeof error === "object" && error !== null && "message" in error && typeof error.message === "string";
}

async function toApiError(response: Response): Promise<ApiError> {
  const requestId = response.headers.get("x-request-id");
  const body: unknown = await response.json().catch(() => null);
  if (isErrorResponse(body)) {
    const { code, message, details, request_id } = body.error;
    return new ApiError(response.status, code, message, request_id ?? requestId, details);
  }
  return new ApiError(
    response.status,
    `http_${response.status}`,
    "Der Server hat unerwartet geantwortet. Bitte versuchen Sie es erneut.",
    requestId,
  );
}

async function send(method: string, path: string, options: RequestOptions, mayRetry = true): Promise<Response> {
  const headers = new Headers({ accept: "application/json" });
  let body: BodyInit | undefined;
  if (options.body instanceof FormData) {
    body = options.body;
  } else if (options.body !== undefined) {
    headers.set("content-type", "application/json");
    body = JSON.stringify(options.body);
  }
  if (method !== "GET" && csrfToken) headers.set("x-csrf-token", csrfToken);

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body,
      signal: options.signal,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "network_error", "Keine Verbindung zum Server. Prüfen Sie Ihre Netzwerkverbindung.");
  }
  if (response.ok) return response;

  const error = await toApiError(response);
  if (error.code === "csrf_failed" && mayRetry && path !== "/auth/login") {
    // A login in another tab replaced the session; fetch its token and repeat the request once.
    const session = await request<SessionInfo>("GET", "/auth/me");
    setCsrfToken(session.csrf_token);
    return send(method, path, options, false);
  }
  throw error;
}

async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const response = await send(method, path, options);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>("GET", path, { query, signal }),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, { body }),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, { body }),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, { body }),
  delete: (path: string) => request<void>("DELETE", path),
};

function filenameFrom(disposition: string | null): string | null {
  if (!disposition) return null;
  const encoded = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(disposition)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded.trim());
    } catch {
      // Malformed encoding: fall through to the plain file name.
    }
  }
  return /filename="?([^";]+)"?/i.exec(disposition)?.[1]?.trim() ?? null;
}

/** Downloads through fetch, so that API errors can be shown instead of replacing the page. */
export async function downloadFile(path: string, fallbackName: string): Promise<string> {
  const response = await send("GET", path, {});
  const name = filenameFrom(response.headers.get("content-disposition")) ?? fallbackName;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  // The browser reads the blob asynchronously after the click.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return name;
}
