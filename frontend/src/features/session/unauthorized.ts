import { ApiError } from "@/lib/api-client";

const LOGIN_PATH = "/login";
/** Tells the login page to explain why the person is there. */
export const SESSION_ENDED = "beendet";

/** Loads the target as a new page, which also drops all cached data of the session. */
export function leaveTo(path: string): void {
  window.location.assign(path);
}

/** An expired session leads to the login page, which returns to the current page afterwards. */
export function redirectIfUnauthorized(error: unknown): void {
  if (!(error instanceof ApiError) || error.status !== 401) return;
  const { pathname, search } = window.location;
  if (pathname === LOGIN_PATH) return;
  leaveTo(`${LOGIN_PATH}?${SESSION_ENDED}=1&weiter=${encodeURIComponent(pathname + search)}`);
}

/** Accepts only paths of this application as return target. */
export function safeReturnPath(value: string | null): string {
  if (!value?.startsWith("/")) return "/";
  const url = new URL(value, window.location.origin);
  // "/.//host" stays on this origin, but its normalised path "//host" would leave the application.
  if (url.origin !== window.location.origin || url.pathname.startsWith("//")) return "/";
  if (url.pathname === LOGIN_PATH) return "/";
  return url.pathname + url.search;
}
