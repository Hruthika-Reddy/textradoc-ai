import "./index.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { ApiError, setSessionExpiredHandler } from "@/api/client";
import { App } from "@/App";
import { ThemedToaster } from "@/components/ThemedToaster";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ME_KEY } from "@/hooks/useAuth";
import { applyTheme, useThemeStore, watchSystemTheme } from "@/store/theme";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // Client errors (403/404/422) will not fix themselves; retry only the rest.
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
});

// A failed refresh means the session is gone: show the login page.
setSessionExpiredHandler(() => {
  // Only matters if someone was signed in; clearing mid-load would strand queries.
  if (!queryClient.getQueryData(ME_KEY)) return;
  queryClient.clear();
  queryClient.setQueryData(ME_KEY, null);
});

applyTheme(useThemeStore.getState().theme);
watchSystemTheme();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={300}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
        <ThemedToaster />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
);
