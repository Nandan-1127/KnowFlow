import { useState } from "react";
import { Link, useLocation } from "@tanstack/react-router";
import {
  Activity,
  BookOpen,
  ChevronsUpDown,
  Database,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  MessagesSquare,
  Plus,
  Workflow,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/lib/AuthContext";
import { useWorkspace } from "@/lib/WorkspaceContext";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, exact: true },
  { to: "/knowledge-bases", label: "Knowledge Bases", icon: Database },
  { to: "/assistant", label: "Assistant", icon: MessagesSquare },
  { to: "/studio", label: "Pipeline Studio", icon: Workflow },
  { to: "/evaluation", label: "Evaluation Lab", icon: FlaskConical },
  { to: "/observability", label: "Observability", icon: Activity },
  { to: "/documentation", label: "Documentation", icon: BookOpen },
];

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5">
      <span className="relative flex h-8 w-8 items-center justify-center rounded-lg bg-foreground text-background">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.9">
          <path d="M4 7h6l2 3h8" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M4 12h4l2 3h10" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="4.5" cy="17.5" r="1.6" />
        </svg>
      </span>
      <span className="leading-none">
        <span className="block font-heading text-[15px] font-semibold tracking-tight text-foreground">KnowFlow</span>
        <span className="kf-label mt-1 block text-[9px]">RAG Lab</span>
      </span>
    </Link>
  );
}

function WorkspaceBlock() {
  const { workspace, workspaces, setWorkspaceId, openCreate } = useWorkspace();
  return (
    <div className="rounded-lg border border-border bg-card p-2">
      <div className="flex items-center justify-between gap-1 px-1">
        <div className="min-w-0">
          <div className="kf-label text-[9px]">Workspace</div>
          <div className="truncate text-[12.5px] font-medium text-foreground">{workspace?.name || "No workspace"}</div>
        </div>
        <button
          type="button"
          onClick={openCreate}
          title="New workspace"
          className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-border text-muted-foreground transition hover:bg-muted hover:text-foreground"
        >
          <Plus className="h-3.5 w-3.5" />
        </button>
      </div>
      {workspaces.length > 1 ? (
        <div className="mt-2 border-t border-border pt-2">
          <div className="relative">
            <select
              value={workspace?.id || ""}
              onChange={(e) => setWorkspaceId(e.target.value)}
              className="kf-select h-8 pl-2 pr-7 text-[12px]"
            >
              {workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function NavLinks({ pathname, onNavigate }) {
  return (
    <nav className="space-y-0.5">
      {NAV.map((item) => {
        const active = item.exact ? pathname === "/" : pathname.startsWith(item.to);
        const Icon = item.icon;
        return (
          <Link
            key={item.to}
            to={item.to}
            onClick={onNavigate}
            className={cn(
              "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] transition",
              active
                ? "bg-foreground text-background shadow-sm"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
          >
            <Icon className="h-[15px] w-[15px] shrink-0" strokeWidth={active ? 2 : 1.7} />
            <span className="truncate">{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

export default function Layout({ children }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { pathname } = useLocation();
  const { user, logout } = useAuth();

  const sidebar = (
    <div className="flex h-full flex-col gap-5 p-4">
      <Brand />
      <WorkspaceBlock />
      <div className="flex-1 overflow-y-auto">
        <NavLinks pathname={pathname} onNavigate={() => setMobileOpen(false)} />
      </div>
      <div className="border-t border-border pt-3">
        <div className="flex items-center gap-2.5 px-1">
          <span className="flex h-7 w-7 items-center justify-center rounded-full bg-primary/10 font-mono text-[10px] font-medium uppercase text-primary">
            {(user?.full_name || user?.email || "U").slice(0, 2)}
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[12px] font-medium text-foreground">{user?.full_name || "Signed in"}</div>
            <div className="truncate text-[10.5px] text-muted-foreground">{user?.email}</div>
          </div>
          <button
            type="button"
            onClick={() => logout()}
            title="Sign out"
            className="flex h-6 w-6 items-center justify-center rounded-md text-muted-foreground transition hover:bg-muted hover:text-foreground"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-background">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[248px] border-r border-border bg-background lg:block">
        {sidebar}
      </aside>

      <div className="sticky top-0 z-20 flex items-center justify-between border-b border-border bg-background/90 px-4 py-3 backdrop-blur lg:hidden">
        <Brand />
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="flex h-9 w-9 items-center justify-center rounded-lg border border-border text-foreground"
        >
          <Menu className="h-4 w-4" />
        </button>
      </div>

      {mobileOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-foreground/30 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-[280px] border-r border-border bg-background">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="absolute right-3 top-3 flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground"
            >
              <X className="h-4 w-4" />
            </button>
            {sidebar}
          </div>
        </div>
      ) : null}

      <main className="lg:pl-[248px]">
        <div className="mx-auto w-full max-w-[1240px] px-4 py-7 md:px-8 md:py-9">{children}</div>
      </main>
    </div>
  );
}