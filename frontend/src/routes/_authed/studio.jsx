import { createFileRoute, Outlet } from "@tanstack/react-router";

// Layout only: the list is studio.index.jsx and one experiment is studio.$experimentId.jsx.
// This file used to render the list itself, so the experiment route never showed (no <Outlet />).
export const Route = createFileRoute("/_authed/studio")({ component: Outlet });
