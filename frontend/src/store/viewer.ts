import { create } from "zustand";

import type { Citation } from "@/types/api";

interface ViewerState {
  /** The citation whose source is open in the side viewer. */
  citation: Citation | null;
  open: (citation: Citation) => void;
  close: () => void;
}

export const useViewerStore = create<ViewerState>((set) => ({
  citation: null,
  open: (citation) => set({ citation }),
  close: () => set({ citation: null }),
}));
