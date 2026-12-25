import { AlertTriangleIcon, RotateCwIcon } from "lucide-react";
import { Component, type ErrorInfo, type ReactNode } from "react";

import { Button } from "@/components/ui/button";

import { EmptyState } from "./EmptyState";
import { isChunkLoadError, reloadOnce } from "./errorRecovery";

interface Props {
  children: ReactNode;
  /** Full-page layout (outside the app shell) instead of an in-page panel. */
  fullPage?: boolean;
}

interface State {
  error: Error | null;
}

/**
 * Shows a recoverable message instead of a blank page when rendering fails.
 *
 * A page whose code cannot be downloaded (a redeploy replaced it, or the dev server
 * dropped the request) is reloaded automatically, once.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page failed to render", error, info.componentStack);
    if (isChunkLoadError(error)) reloadOnce();
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const chunk = isChunkLoadError(error);
    return (
      <div
        role="alert"
        className={
          this.props.fullPage
            ? "grid min-h-screen place-items-center p-6"
            : "p-6"
        }
      >
        <EmptyState
          icon={AlertTriangleIcon}
          title={chunk ? "This page didn't load" : "Something went wrong"}
          description={
            chunk
              ? "Part of the app couldn't be downloaded, usually because of a brief connection problem or a new version. Reloading fixes it."
              : "An unexpected error stopped this page. Reloading usually fixes it; if it keeps happening, the details are in the browser console."
          }
          action={
            <Button onClick={() => window.location.reload()}>
              <RotateCwIcon /> Reload
            </Button>
          }
        />
      </div>
    );
  }
}
