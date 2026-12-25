import { create } from "zustand";
import { persist } from "zustand/middleware";

interface PreferencesState {
  /** Show a "read aloud" button on answers. */
  readAloud: boolean;
  /** Read each new answer aloud as soon as it finishes. */
  autoRead: boolean;
  setReadAloud: (value: boolean) => void;
  setAutoRead: (value: boolean) => void;
}

/** Device-local preferences (the answer language lives on the account instead). */
export const usePreferences = create<PreferencesState>()(
  persist(
    (set) => ({
      readAloud: true,
      autoRead: false,
      setReadAloud: (readAloud) => set(readAloud ? { readAloud } : { readAloud, autoRead: false }),
      setAutoRead: (autoRead) => set(autoRead ? { autoRead, readAloud: true } : { autoRead }),
    }),
    { name: "documind-preferences" },
  ),
);
