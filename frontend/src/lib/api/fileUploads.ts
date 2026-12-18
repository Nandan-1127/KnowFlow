// POST /uploads is multipart, which client.ts cannot send (it always JSON-encodes the body). To keep client.ts
// unchanged this module does its own fetch and reuses the client's token and single-flight refresh.
// Named fileUploads.ts (the old stub uploads.js is gone).
import { ApiError, NetworkError, getAccessToken, refreshAccessToken } from "./client";
import type { paths } from "./schema";
import type { Schemas } from "./types";

const BASE_URL: string = ((import.meta.env.VITE_API_URL as string | undefined) ?? "/api").replace(/\/+$/, "");

async function postForm<T>(path: keyof paths, form: FormData, signal?: AbortSignal): Promise<T> {
  const attempt = async (token: string | null): Promise<Response> => {
    const headers = new Headers({ Accept: "application/json" }); // no Content-Type: the browser adds the multipart boundary
    if (token) headers.set("Authorization", `Bearer ${token}`);
    try {
      return await fetch(`${BASE_URL}${path}`, { method: "POST", body: form, headers, credentials: "include", signal });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new NetworkError();
    }
  };

  const sentWith = getAccessToken();
  let res = await attempt(sentWith);
  if (res.status === 401) {
    const latest = getAccessToken();
    const token = latest && latest !== sentWith ? latest : await refreshAccessToken();
    // Known limit: client.ts's onAuthLost signal is private, so a session that is really gone is reported by the next normal request.
    if (!token) throw new ApiError(401, "Your session has expired. Please log in again.");
    res = await attempt(token);
  }
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    const message = typeof detail === "string" && detail ? detail : res.status >= 500 ? "The server had a problem. Try again." : `Request failed (${res.status})`;
    throw new ApiError(res.status, message, body);
  }
  return body as T;
}

/** Stores the file and returns its id; pass that id as `file_id` to createDocument. */
export const uploadFile = (file: File, signal?: AbortSignal) => {
  const form = new FormData();
  form.append("file", file);
  return postForm<Schemas["UploadOut"]>("/uploads", form, signal);
};
