// TanStack Query hooks for Pipeline Studio. An experiment is "preparing" while shadow knowledge bases are built
// in the background; the list and the detail poll (useStatusPolling) until no row is preparing, then stop by themselves.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { createExperiment, deleteExperiment, getExperiment, listExperiments } from "../experiments";
import { queryKeys } from "../queryKeys";
import type { Schemas } from "../types";
import { useStatusPolling } from "./useStatusPolling";

export const useExperiments = (workspaceId: string) =>
  useStatusPolling({
    queryKey: queryKeys.experiments.list(workspaceId),
    queryFn: () => listExperiments(workspaceId),
    enabled: Boolean(workspaceId),
    staleTime: 0,
  });

/** { experiment, kb }. Polls while experiment.status is "preparing". */
export const useExperiment = (experimentId: string) =>
  useStatusPolling({
    queryKey: queryKeys.experiments.detail(experimentId),
    queryFn: () => getExperiment(experimentId),
    enabled: Boolean(experimentId),
    staleTime: 0,
  });

/** POST /experiments (201). The screen shows the error itself (a 422 names the bad field). */
export function useCreateExperiment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ExperimentCreate"]) => createExperiment(body),
    meta: { silent: true },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.experiments.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.workspaces.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.traces.all });
    },
  });
}

export function useDeleteExperiment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (experimentId: string) => deleteExperiment(experimentId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.experiments.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.workspaces.all });
    },
  });
}
