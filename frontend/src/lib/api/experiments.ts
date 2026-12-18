import { call } from "./typed";
import type { Schemas } from "./types";

export const listExperiments = (workspaceId: string) =>
  call("get", "/workspaces/{workspace_id}/experiments", { path: { workspace_id: workspaceId } });

/** 201; `status` may be "preparing" while variant copies are built. Poll getExperiment. */
export const createExperiment = (body: Schemas["ExperimentCreate"]) => call("post", "/experiments", { body });

export const getExperiment = (experimentId: string) =>
  call("get", "/experiments/{experiment_id}", { path: { experiment_id: experimentId } });

export const deleteExperiment = (experimentId: string) =>
  call("delete", "/experiments/{experiment_id}", { path: { experiment_id: experimentId } });
