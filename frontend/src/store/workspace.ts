import { create } from "zustand";
import { persist } from "zustand/middleware";

interface WorkspaceState {
  /** Last workspace opened, so /app returns to it. */
  lastWorkspaceId: string | null;
  setLastWorkspaceId: (id: string) => void;
}

export const useWorkspaceStore = create<WorkspaceState>()(
  persist(
    (set) => ({
      lastWorkspaceId: null,
      setLastWorkspaceId: (id) => set({ lastWorkspaceId: id }),
    }),
    { name: "documind-workspace" },
  ),
);
