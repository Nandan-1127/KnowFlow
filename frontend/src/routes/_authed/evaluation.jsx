import { createFileRoute, Outlet } from "@tanstack/react-router";

// Layout only: the list is evaluation.index.jsx and one dataset is evaluation.$datasetId.jsx.
// This file used to render the list itself, so the dataset route never showed (no <Outlet />).
export const Route = createFileRoute("/_authed/evaluation")({ component: Outlet });
