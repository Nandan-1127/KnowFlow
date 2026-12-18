import { useQuery, type QueryKey, type UseQueryOptions, type UseQueryResult } from "@tanstack/react-query";

/** Backend values that mean "work is still going": documents queued/processing, experiments preparing. */
export const PENDING_STATUSES: readonly string[] = ["queued", "processing", "preparing"];
const WRAPPER_KEYS = ["experiment", "kb", "documents", "items"] as const;

/** True when the data (or an item or wrapper inside it) is still pending, or a re-embedding job is running (`embedding_target`). */
export function hasPendingStatus(data: unknown, depth = 0): boolean {
  if (Array.isArray(data)) return depth < 2 && data.some((item) => hasPendingStatus(item, depth + 1));
  if (data === null || typeof data !== "object") return false;
  const record = data as Record<string, unknown>;
  if (typeof record.status === "string" && PENDING_STATUSES.includes(record.status)) return true;
  if (typeof record.embedding_target === "string" && record.embedding_target) return true;
  return depth < 1 && WRAPPER_KEYS.some((key) => hasPendingStatus(record[key], depth + 1));
}

type PollingOptions<TData, TError> = Omit<UseQueryOptions<TData, TError, TData, QueryKey>, "refetchInterval"> & {
  intervalMs?: number;
  /** Override what "pending" means for this query. Default: hasPendingStatus. */
  isPending?: (data: TData | undefined) => boolean;
};

/** A normal query that refetches while the data is pending and stops by itself otherwise (or after an error). The wait grows slowly, up to 10 s. */
export function useStatusPolling<TData, TError = Error>(options: PollingOptions<TData, TError>): UseQueryResult<TData, TError> {
  const { intervalMs = 2000, isPending = hasPendingStatus, ...rest } = options;
  return useQuery<TData, TError, TData, QueryKey>({
    ...rest,
    refetchIntervalInBackground: false,
    refetchInterval: (query) =>
      query.state.status === "error" || !isPending(query.state.data)
        ? false
        : Math.min(intervalMs + query.state.dataUpdateCount * 250, 10_000),
  });
}
