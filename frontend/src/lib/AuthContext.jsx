import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo } from "react";
import { loadSession, logout as apiLogout } from "@/lib/api/auth";
import { onAuthLost, setAccessToken } from "@/lib/api/client";
import { currentPath } from "@/lib/authReturnTo";

// Real auth (FastAPI /auth/*). The exported shape is unchanged: user, isAuthenticated, isLoadingAuth,
// authError, refresh, logout, navigateToLogin. The access token is held in memory by lib/api/client.ts.
export const authQuery = queryOptions({
  queryKey: ["auth", "me"],
  queryFn: async () => ({ user: await loadSession(), error: null }),
  staleTime: Infinity,
  retry: false,
});

const AUTH_PAGES = new Set(["/login", "/register", "/forgot-password", "/reset-password"]);
const WORKSPACE_KEY = "knowflow.workspace"; // WorkspaceContext's remembered selection

const AuthContext = createContext(null);

function navigateToLogin() {
  window.location.assign(`/login?returnTo=${encodeURIComponent(currentPath())}`);
}

export function AuthProvider({ children }) {
  const queryClient = useQueryClient();
  const { data, error, isPending } = useQuery(authQuery);

  // A request got 401 and the single refresh attempt failed: the session is gone.
  useEffect(
    () =>
      onAuthLost(() => {
        queryClient.clear();
        if (!AUTH_PAGES.has(window.location.pathname)) navigateToLogin();
      }),
    [queryClient],
  );

  const value = useMemo(
    () => ({
      user: data?.user ?? null,
      isAuthenticated: !!data?.user,
      isLoadingAuth: isPending,
      authError: data?.error ?? (error ? { type: "unknown", message: error.message ?? "Failed to load session" } : null),
      refresh: () => queryClient.fetchQuery({ ...authQuery, staleTime: 0 }),
      logout: async () => {
        try {
          await apiLogout();
        } catch {
          /* the cookie may survive if the API is down; the access token is dropped either way */
        }
        setAccessToken(null);
        try {
          window.localStorage.removeItem(WORKSPACE_KEY);
        } catch {
          /* storage unavailable */
        }
        // A full page load wipes every in-memory cache, so the next user starts from nothing.
        window.location.assign("/login");
      },
      navigateToLogin,
    }),
    [data, error, isPending, queryClient],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within <AuthProvider>");
  return ctx;
}
