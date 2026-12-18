// Typed fetch wrapper for the KnowFlow API.
//
// - Base URL: VITE_API_URL if set, otherwise "/api" (the Vite dev proxy forwards it to the backend, so the
//   browser sees one origin and the httpOnly refresh cookie works on localhost).
// - The access token lives in this module's memory only. It is never written to localStorage or sessionStorage.
// - The refresh token is an httpOnly cookie that JavaScript cannot read; `credentials: "include"` sends it.
// - On a 401 the client refreshes once and retries once. All concurrent refreshes share ONE in-flight promise
//   (single-flight), because the backend rotates the cookie on every refresh and rejects a reused one.
//   This is per browser tab; two separate tabs refreshing at the same instant can still race.

const BASE_URL: string = ((import.meta.env.VITE_API_URL as string | undefined) ?? "/api").replace(/\/+$/, "");

let accessToken: string | null = null;

export const getAccessToken = (): string | null => accessToken;
export const setAccessToken = (token: string | null): void => {
  accessToken = token;
};

/** The server answered with an error status. `message` is safe to show to the user. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/** The server could not be reached at all (offline, proxy down, API not running). */
export class NetworkError extends Error {
  constructor(message = "Could not reach the server. Is the API running?") {
    super(message);
    this.name = "NetworkError";
  }
}

// FastAPI: {"detail": "text"} or, for validation errors, {"detail": [{"loc": [...], "msg": "..."}]}.
function messageFrom(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const msgs = detail
      .map((item) => (item as { msg?: unknown } | null)?.msg)
      .filter((msg): msg is string => typeof msg === "string");
    if (msgs.length > 0) return msgs.join("; ");
  }
  return status >= 500 ? "The server had a problem. Try again." : `Request failed (${status})`;
}

async function send(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  try {
    return await fetch(`${BASE_URL}${path}`, { ...init, headers, credentials: "include" });
  } catch {
    throw new NetworkError();
  }
}

async function parse<T>(res: Response): Promise<T> {
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const body: unknown = text ? safeJson(text) : null;
  if (!res.ok) throw new ApiError(res.status, messageFrom(res.status, body), body);
  return body as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

// ---- single-flight refresh ----------------------------------------------------------------------------

type AccessTokenResponse = { access_token: string; token_type: string; expires_in: number };

let refreshInFlight: Promise<string | null> | null = null;

/**
 * Exchanges the refresh cookie for a new access token and stores it.
 * Resolves with the new token, or null when the server says there is no valid session (401).
 * Rejects (NetworkError / ApiError 5xx) when the answer is unknown: that is not a sign-out.
 * Every caller that arrives while a refresh is running gets the same promise.
 */
export function refreshAccessToken(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      const res = await send("/auth/refresh", { method: "POST" }, null);
      if (res.status === 401) {
        accessToken = null;
        return null;
      }
      const data = await parse<AccessTokenResponse>(res);
      accessToken = data.access_token;
      return accessToken;
    })().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

// ---- "the session is gone" signal ---------------------------------------------------------------------

type AuthLostListener = () => void;
const authLostListeners = new Set<AuthLostListener>();

/** Called when a request got 401 and the one refresh attempt also failed. Returns an unsubscribe function. */
export function onAuthLost(listener: AuthLostListener): () => void {
  authLostListeners.add(listener);
  return () => {
    authLostListeners.delete(listener);
  };
}

function signalAuthLost(): void {
  accessToken = null;
  authLostListeners.forEach((listener) => listener());
}

// ---- requests -----------------------------------------------------------------------------------------

export type RequestOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /** false for login/register/forgot/reset: no Bearer header, and a 401 is just an error (no refresh, no logout). */
  auth?: boolean;
  signal?: AbortSignal;
};

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, signal } = options;
  const init: RequestInit = { method, signal, body: body === undefined ? undefined : JSON.stringify(body) };

  if (!auth) return parse<T>(await send(path, init, null));

  const sentWith = accessToken;
  const res = await send(path, init, sentWith);
  if (res.status !== 401) return parse<T>(res);

  // 401: use a newer token if another request already refreshed, otherwise refresh (shared, once).
  const newer = accessToken && accessToken !== sentWith ? accessToken : await refreshAccessToken();
  if (!newer) {
    signalAuthLost();
    throw new ApiError(401, "Your session has expired. Please log in again.");
  }
  const retry = await send(path, init, newer);
  if (retry.status === 401) {
    signalAuthLost();
    throw new ApiError(401, "Your session has expired. Please log in again.");
  }
  return parse<T>(retry);
}

export const api = {
  get: <T>(path: string, options?: Omit<RequestOptions, "method" | "body">) => request<T>(path, { ...options, method: "GET" }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, "method" | "body">) =>
    request<T>(path, { ...options, method: "POST", body }),
};
