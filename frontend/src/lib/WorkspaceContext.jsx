import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { useCreateWorkspace, useWorkspacesQuery } from "@/lib/api/hooks";
import WorkspaceCreateDialog from "@/components/WorkspaceCreateDialog";

const WorkspaceContext = createContext(null);
const NO_WORKSPACES = [];
const STORAGE_KEY = "knowflow.workspace";

export function WorkspaceProvider({ children }) {
  const query = useWorkspacesQuery();
  const createMutation = useCreateWorkspace();
  const workspaces = query.data ?? NO_WORKSPACES;
  const [selectedId, setSelectedId] = useState(() => {
    try {
      return window.localStorage.getItem(STORAGE_KEY) || "";
    } catch (error) {
      return "";
    }
  });
  const [createOpen, setCreateOpen] = useState(false);

  // The active workspace is derived: the chosen one if it still exists, otherwise the first one. Nothing is created here.
  const workspaceId = workspaces.some((item) => item.id === selectedId) ? selectedId : workspaces[0]?.id || "";
  const loading = query.isPending;
  const { refetch } = query;

  const select = useCallback((id) => {
    setSelectedId(id);
    try {
      window.localStorage.setItem(STORAGE_KEY, id);
    } catch (error) {
      /* storage unavailable */
    }
  }, []);

  const { mutateAsync } = createMutation;
  const create = useCallback(
    async (values) => {
      const created = await mutateAsync(values);
      select(created.id);
      setCreateOpen(false);
      return created;
    },
    [mutateAsync, select]
  );

  const refresh = useCallback(() => refetch(), [refetch]);

  const value = useMemo(
    () => ({
      workspaces,
      workspace: workspaces.find((item) => item.id === workspaceId) || null,
      workspaceId,
      setWorkspaceId: select,
      loading,
      error: query.error,
      createOpen,
      openCreate: () => setCreateOpen(true),
      closeCreate: () => setCreateOpen(false),
      createWorkspace: create,
      refresh,
    }),
    [workspaces, workspaceId, loading, query.error, createOpen, select, create, refresh]
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
      <WorkspaceCreateDialog open={createOpen} onOpenChange={setCreateOpen} onSubmit={create} />
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}