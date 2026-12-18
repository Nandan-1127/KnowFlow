import { redirect } from "@tanstack/react-router";
import { DefaultCatchBoundary } from "@/components/DefaultCatchBoundary";
import { authQuery } from "@/lib/AuthContext";

/**
 * The login gate for the pathless layout route src/routes/_authed.jsx, which guards every route under
 * src/routes/_authed/ (their URLs carry no "_authed" segment):
 *
 *   createFileRoute("/_authed")({ beforeLoad: requireSignedIn, errorComponent: AuthGateError, ... })
 *
 * beforeLoad reads the visitor from the QueryClient's cached `authQuery` (shared with useAuth()), which on a
 * fresh page load does one silent refresh and then GET /auth/me. Signed out -> /login with the way back.
 * Children read the visitor with `Route.useRouteContext().user`.
 */
export async function requireSignedIn({ context, location }) {
  // An outage (API down, 5xx) is not a sign-out: it rejects here and reaches the error boundary,
  // whose "Try again" asks the server again (a failed query caches nothing).
  const { user } = await context.queryClient.ensureQueryData(authQuery);
  if (user) return { user };
  throw redirect({ to: "/login", search: { returnTo: location.href } });
}

export function AuthGateError({ error }) {
  return <DefaultCatchBoundary error={error} />;
}
