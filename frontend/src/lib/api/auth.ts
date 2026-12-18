// Calls to /auth/* (backend: backend/app/api/v1/auth.py).
import { ApiError, api, getAccessToken, refreshAccessToken, setAccessToken } from "./client";

export type User = { id: string; email: string; full_name: string | null; role: string };
type AccessTokenResponse = { access_token: string; token_type: string; expires_in: number };

/** Creates the account only. It does not log in, and the email address is not verified. */
export const register = (body: { email: string; password: string; full_name?: string }) =>
  api.post<User>("/auth/register", body, { auth: false });

/** On success the access token is kept in memory; the refresh cookie is set by the server. */
export async function login(email: string, password: string): Promise<void> {
  const res = await api.post<AccessTokenResponse>("/auth/login", { email, password }, { auth: false });
  setAccessToken(res.access_token);
}

/** Revokes the refresh token server-side and clears the cookie. Always drops the in-memory access token. */
export async function logout(): Promise<void> {
  try {
    await api.post<void>("/auth/logout", undefined, { auth: false });
  } finally {
    setAccessToken(null);
  }
}

export const me = () => api.get<User>("/auth/me");

export const forgotPassword = (email: string) =>
  api.post<{ message: string }>("/auth/forgot-password", { email }, { auth: false });

export const resetPassword = (token: string, password: string) =>
  api.post<void>("/auth/reset-password", { token, password }, { auth: false });

/**
 * App start: use the token in memory, or try one silent refresh (cookie), then GET /auth/me.
 * Resolves null when there is no valid session. Rejects only when the answer is unknown
 * (API unreachable, 5xx), so an outage is never mistaken for a sign-out.
 */
export async function loadSession(): Promise<User | null> {
  if (!getAccessToken() && !(await refreshAccessToken())) return null;
  try {
    return await me();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}
