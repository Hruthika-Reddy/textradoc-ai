import { create } from "zustand";
import { persist } from "zustand/middleware";

interface PreferencesState {
  readAloud: boolean;
  autoRead: boolean;
  setReadAloud: (value: boolean) => void;
  setAutoRead: (value: boolean) => void;
}

/** Preferences stored on this device. */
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
