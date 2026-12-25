import { Toaster } from "sonner";

import { useThemeStore } from "@/store/theme";

export function ThemedToaster() {
  const theme = useThemeStore((s) => s.theme);
  return <Toaster theme={theme} richColors closeButton position="bottom-right" />;
}
