import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "../client";
import { toastError } from "./errors";

declare module "@tanstack/react-query" {
  interface Register {
    queryMeta: { silent?: boolean };
    mutationMeta: { silent?: boolean };
  }
}

/** No retry on 4xx (the request itself is wrong); otherwise at most one retry. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 1;
}

// One client per router (see router.jsx). Mutations never retry: a repeated POST could create a second row.
export const createQueryClient = () =>
  new QueryClient({
    queryCache: new QueryCache({
      // A failed first load is shown by the screen itself; toast only when a background refetch fails over data already on screen.
      onError: (error, query) => {
        if (query.state.data !== undefined && !query.meta?.silent) toastError(error);
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _variables, _context, mutation) => {
        if (!mutation.meta?.silent) toastError(error);
      },
    }),
    defaultOptions: {
      queries: { staleTime: 30_000, refetchOnWindowFocus: false, retry: shouldRetry },
      mutations: { retry: false },
    },
  });
