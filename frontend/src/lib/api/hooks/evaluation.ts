// TanStack Query hooks for the Evaluation Lab: datasets, one dataset with its runs, and runs.
// POST /datasets/{id}/runs is synchronous and can be slow: the mutation stays pending until the run is finished.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createDataset, createRun, deleteDataset, deleteRun, getDataset, listDatasets, updateDataset } from "../datasets";
import { queryKeys } from "../queryKeys";
import type { Schemas } from "../types";

export const useDatasets = (workspaceId: string) =>
  useQuery({
    queryKey: queryKeys.datasets.list(workspaceId),
    queryFn: () => listDatasets(workspaceId),
    enabled: Boolean(workspaceId),
    staleTime: 0,
  });

/** { dataset, kb, runs } */
export const useDataset = (datasetId: string) =>
  useQuery({
    queryKey: queryKeys.datasets.detail(datasetId),
    queryFn: () => getDataset(datasetId),
    enabled: Boolean(datasetId),
    staleTime: 0,
  });

function useRefreshDatasets() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.datasets.all }),
      queryClient.invalidateQueries({ queryKey: queryKeys.workspaces.all }),
    ]);
}

export function useCreateDataset() {
  const refresh = useRefreshDatasets();
  return useMutation({ mutationFn: (body: Schemas["DatasetCreate"]) => createDataset(body), meta: { silent: true }, onSuccess: refresh });
}

/** PATCH name, description and/or questions. A 422 lists the labels that do not match (the screen shows them). */
export function useUpdateDataset(datasetId: string) {
  const refresh = useRefreshDatasets();
  return useMutation({
    mutationFn: (body: Schemas["DatasetPatch"]) => updateDataset(datasetId, body),
    meta: { silent: true },
    onSuccess: refresh,
  });
}

export function useDeleteDataset() {
  const refresh = useRefreshDatasets();
  return useMutation({ mutationFn: (datasetId: string) => deleteDataset(datasetId), onSuccess: refresh });
}

export function useCreateRun(datasetId: string) {
  const refresh = useRefreshDatasets();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["RunCreate"]) => createRun(datasetId, body),
    meta: { silent: true },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.traces.all });
      return refresh();
    },
  });
}

export function useDeleteRun() {
  const refresh = useRefreshDatasets();
  return useMutation({ mutationFn: (runId: string) => deleteRun(runId), onSuccess: refresh });
}
