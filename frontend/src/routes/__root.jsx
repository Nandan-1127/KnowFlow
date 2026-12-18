import { Outlet, createRootRoute } from "@tanstack/react-router";
import { DefaultCatchBoundary } from "@/components/DefaultCatchBoundary";
import { NotFound } from "@/components/NotFound";
import { Toaster } from "@/components/ui/sonner";
import { AuthProvider } from "@/lib/AuthContext";

export const Route = createRootRoute({
  errorComponent: DefaultCatchBoundary,
  notFoundComponent: () => <NotFound />,
  component: RootComponent,
});

function RootComponent() {
  return (
    <AuthProvider>
      <div role="status" className="border-b bg-muted py-1 pr-4 pl-4 lg:pl-72 text-center text-xs text-muted-foreground">
        All data comes from your own FastAPI backend. Email is not verified and no email is sent. Labels are shown as the
        backend reports them: “heuristic-rerank” and “hashed-128” are heuristics, not neural models; “cross-encoder” is neural (see Documentation).
      </div>
      <Outlet />
      <Toaster />
    </AuthProvider>
  );
}
