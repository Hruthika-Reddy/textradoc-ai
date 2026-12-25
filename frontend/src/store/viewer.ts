import { create } from "zustand";

import type { Citation } from "@/types/api";

interface ViewerState {
  citation: Citation | null;
  open: (citation: Citation) => void;
  close: () => void;
}

export const useViewerStore = create<ViewerState>((set) => ({
  citation: null,
  open: (citation) => set({ citation }),
  close: () => set({ citation: null }),
}));
