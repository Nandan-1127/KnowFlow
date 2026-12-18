import { createFileRoute, Outlet } from "@tanstack/react-router";

// Layout only: the list is assistant.index.jsx and one chat is assistant.$conversationId.jsx.
// This file used to render the list itself, so the conversation route never showed (no <Outlet />).
export const Route = createFileRoute("/_authed/assistant")({ component: Outlet });
