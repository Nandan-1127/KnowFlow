// TanStack Query hooks for workspaces and the Overview stats. No call here creates anything on a GET.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { queryKeys } from "../queryKeys";
import { createWorkspace, fetchWorkspaceStats, listWorkspaces, type Workspace } from "../workspaces";

export const useWorkspacesQuery = () => useQuery({ queryKey: queryKeys.workspaces.list(), queryFn: () => listWorkspaces() });

export function useCreateWorkspace() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (values: { name: string; description?: string }) => createWorkspace(values),
    meta: { silent: true }, // the create dialog shows the message itself
    onSuccess: (created) => {
      queryClient.setQueryData<Workspace[]>(queryKeys.workspaces.list(), (previous) => [created, ...(previous ?? [])]);
      void queryClient.invalidateQueries({ queryKey: queryKeys.workspaces.list() });
    },
  });
}

/** GET /workspaces/{id}/stats. Disabled until a workspace is chosen. */
export const useWorkspaceStats = (workspaceId: string) =>
  useQuery({
    queryKey: queryKeys.workspaces.stats(workspaceId),
    queryFn: () => fetchWorkspaceStats(workspaceId),
    enabled: Boolean(workspaceId),
    staleTime: 0, // counts change after every upload, so reload when the Overview is opened
  });
