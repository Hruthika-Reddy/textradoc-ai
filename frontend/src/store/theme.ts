import { create } from "zustand";
import { persist } from "zustand/middleware";

export type Theme = "light" | "dark" | "system";

interface ThemeState {
  theme: Theme;
  setTheme: (theme: Theme) => void;
}

const media = () => window.matchMedia("(prefers-color-scheme: dark)");

/** Put the "dark" class on <html> for the chosen (or system) theme. */
export function applyTheme(theme: Theme): void {
  const dark = theme === "dark" || (theme === "system" && media().matches);
  document.documentElement.classList.toggle("dark", dark);
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      theme: "system",
      setTheme: (theme) => {
        applyTheme(theme);
        set({ theme });
      },
    }),
    { name: "documind-theme" },
  ),
);

/** Follow OS changes while the theme is "system". */
export function watchSystemTheme(): () => void {
  const listener = () => {
    if (useThemeStore.getState().theme === "system") applyTheme("system");
  };
  media().addEventListener("change", listener);
  return () => media().removeEventListener("change", listener);
}
