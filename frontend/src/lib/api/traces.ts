import type { paths } from "./schema";
import { call } from "./typed";

// Taken from the generated query type: kind is "assistant" | "studio" | "evaluation", status is "ok" | "warning" | "error".
export type TraceFilters = NonNullable<paths["/workspaces/{workspace_id}/traces"]["get"]["parameters"]["query"]>;

export const listTraces = (workspaceId: string, query: TraceFilters = {}) =>
  call("get", "/workspaces/{workspace_id}/traces", { path: { workspace_id: workspaceId }, query });

export const getTraceStats = (workspaceId: string) =>
  call("get", "/workspaces/{workspace_id}/traces/stats", { path: { workspace_id: workspaceId } });

export const getTrace = (traceId: string) => call("get", "/traces/{trace_id}", { path: { trace_id: traceId } });
