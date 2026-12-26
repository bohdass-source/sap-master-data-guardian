/**
 * Streams /api/v1/* to the backend. BACKEND_URL is read per request, so one image works in every environment
 * (rewrites in next.config would freeze it at build time).
 */
export const dynamic = "force-dynamic";

const API_PREFIX = "/api/v1/";
const DEFAULT_BACKEND_URL = "http://localhost:8010";

const REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "content-type",
  "cookie",
  "origin",
  "user-agent",
  "x-csrf-token",
];
const RESPONSE_HEADERS = [
  "cache-control",
  "content-disposition",
  "content-type",
  "retry-after",
  "x-content-type-options",
  "x-request-id",
];

function errorResponse(status: number, code: string, message: string): Response {
  return Response.json({ error: { code, message, details: null, request_id: null } }, { status });
}

/** The URL parser resolves "..", also percent-encoded, so the prefix is checked on the final path. */
function targetUrl(requestUrl: string): URL | null {
  const { pathname, search } = new URL(requestUrl);
  if (/%2f|%5c|\\/i.test(pathname)) return null;
  const base = new URL(process.env.BACKEND_URL ?? DEFAULT_BACKEND_URL);
  const target = new URL(pathname + search, base);
  return target.origin === base.origin && target.pathname.startsWith(API_PREFIX) ? target : null;
}

async function forward(request: Request): Promise<Response> {
  const target = targetUrl(request.url);
  if (!target) return errorResponse(404, "not_found", "Die Ressource wurde nicht gefunden.");

  const headers = new Headers({ "accept-encoding": "identity" });
  for (const name of REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }

  // Node's fetch needs half duplex to stream a request body; the DOM types do not know the option.
  const init: RequestInit & { duplex: "half" } = {
    method: request.method,
    headers,
    body: request.body,
    duplex: "half",
    redirect: "manual",
    cache: "no-store",
    signal: request.signal,
  };

  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    return errorResponse(
      502,
      "backend_unreachable",
      "Der Anwendungsserver ist nicht erreichbar. Bitte versuchen Sie es in Kürze erneut.",
    );
  }

  const responseHeaders = new Headers();
  for (const name of RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) responseHeaders.set(name, value);
  }
  for (const cookie of upstream.headers.getSetCookie()) responseHeaders.append("set-cookie", cookie);

  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export {
  forward as DELETE,
  forward as GET,
  forward as PATCH,
  forward as POST,
  forward as PUT,
};
