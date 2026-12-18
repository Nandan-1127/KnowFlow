import { createFileRoute, Outlet } from "@tanstack/react-router";
import { AuthGateError, requireSignedIn } from "@/components/auth/AuthGate";
import Layout from "@/components/Layout";
import { WorkspaceProvider } from "@/lib/WorkspaceContext";

export const Route = createFileRoute("/_authed")({
  beforeLoad: requireSignedIn,
  errorComponent: AuthGateError,
  component: AuthedLayout,
});

function AuthedLayout() {
  return (
    <WorkspaceProvider>
      <Layout>
        <Outlet />
      </Layout>
    </WorkspaceProvider>
  );
}