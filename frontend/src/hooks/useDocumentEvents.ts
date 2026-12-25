import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { refreshSession } from "@/api/client";
import { documentApi } from "@/api/endpoints";
import type { DocumentItem, DocumentStatusEvent, Page } from "@/types/api";

export const documentsKey = (ws: string) => ["documents", ws] as const;

function applyEvent(client: QueryClient, ws: string, event: DocumentStatusEvent): void {
  let known = false;
  client.setQueriesData<Page<DocumentItem>>({ queryKey: documentsKey(ws) }, (page) => {
    if (!page) return page;
    return {
      ...page,
      items: page.items.map((doc) => {
        if (doc.id !== event.document_id) return doc;
        known = true;
        return { ...doc, status: event.status, progress: event.progress, error_message: event.error };
      }),
    };
  });
  // Finished documents gain fields (pages, language) the event does not carry.
  if (!known || event.status === "ready" || event.status === "failed") {
    void client.invalidateQueries({ queryKey: documentsKey(ws) });
  }
}

/**
 * Live ingestion progress for a workspace over Server-Sent Events. Updates the
 * cached document lists in place; reconnects (refreshing the session) on errors.
 */
export function useDocumentEvents(workspaceId: string | null): void {
  const client = useQueryClient();
  useEffect(() => {
    if (!workspaceId) return;
    let source: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    let stopped = false;

    const connect = () => {
      source = new EventSource(documentApi.eventsUrl(workspaceId), { withCredentials: true });
      source.addEventListener("open", () => {
        attempts = 0;
      });
      source.addEventListener("status", (message) => {
        applyEvent(client, workspaceId, JSON.parse((message as MessageEvent<string>).data));
      });
      source.addEventListener("error", () => {
        source?.close();
        if (stopped) return;
        attempts += 1;
        const delay = Math.min(30_000, 1000 * 2 ** attempts);
        // The access cookie may have expired: refresh before reconnecting.
        retry = setTimeout(() => void refreshSession().finally(() => !stopped && connect()), delay);
      });
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      source?.close();
    };
  }, [workspaceId, client]);
}
