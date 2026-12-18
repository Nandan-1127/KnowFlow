import { call } from "./typed";
import type { Schemas } from "./types";

export const listDatasets = (workspaceId: string) =>
  call("get", "/workspaces/{workspace_id}/datasets", { path: { workspace_id: workspaceId } });

export const createDataset = (body: Schemas["DatasetCreate"]) => call("post", "/datasets", { body });

export const getDataset = (datasetId: string) => call("get", "/datasets/{dataset_id}", { path: { dataset_id: datasetId } });

export const updateDataset = (datasetId: string, body: Schemas["DatasetPatch"]) =>
  call("patch", "/datasets/{dataset_id}", { path: { dataset_id: datasetId }, body });

// No screen calls deleteDataset today (spec section c); it exists only so every dataset route has a typed function.
export const deleteDataset = (datasetId: string) => call("delete", "/datasets/{dataset_id}", { path: { dataset_id: datasetId } });

/** 201 after the run finished (synchronous, can be slow). */
export const createRun = (datasetId: string, body: Schemas["RunCreate"], signal?: AbortSignal) =>
  call("post", "/datasets/{dataset_id}/runs", { path: { dataset_id: datasetId }, body, signal });

export const deleteRun = (runId: string) => call("delete", "/runs/{run_id}", { path: { run_id: runId } });
