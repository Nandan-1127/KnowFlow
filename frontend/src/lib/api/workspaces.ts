// Real calls: GET /workspaces and POST /workspaces (backend scopes both to the signed-in user).
import { api } from "./client";
import { call } from "./typed";
import type { Schemas } from "./types";

export type Workspace = Schemas["WorkspaceOut"];

export const listWorkspaces = () => api.get<Workspace[]>("/workspaces");

export const createWorkspace = (values: { name: string; description?: string }) =>
  api.post<Workspace>("/workspaces", values);

/** GET /workspaces/{id}/stats (used by the Overview through hooks/workspaces.ts). */
export const fetchWorkspaceStats = (workspaceId: string) =>
  call("get", "/workspaces/{workspace_id}/stats", { path: { workspace_id: workspaceId } });
