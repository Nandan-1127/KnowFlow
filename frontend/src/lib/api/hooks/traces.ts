// TanStack Query hooks for Observability. The detail hook `useTrace` lives in assistant.ts (shared with the Assistant).
// No timer: lists reload on mount, on "Refresh", and whenever a message, experiment or evaluation run invalidates ["traces"].
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { queryKeys } from "../queryKeys";
import { getTraceStats, listTraces, type TraceFilters } from "../traces";

export const TRACE_PAGE_SIZE = 50; // backend allows 1..100

export const useTraces = (workspaceId: string, filters: TraceFilters = {}) =>
  useQuery({
    queryKey: queryKeys.traces.list(workspaceId, filters),
    queryFn: () => listTraces(workspaceId, filters),
    enabled: Boolean(workspaceId),
    staleTime: 0,
    placeholderData: keepPreviousData,
    meta: { silent: true },
  });

export const useTraceStats = (workspaceId: string) =>
  useQuery({
    queryKey: queryKeys.traces.stats(workspaceId),
    queryFn: () => getTraceStats(workspaceId),
    enabled: Boolean(workspaceId),
    staleTime: 0,
    meta: { silent: true },
  });
