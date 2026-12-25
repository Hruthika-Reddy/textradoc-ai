import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessagesSquareIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { chatApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { canEdit, useCurrentWorkspace } from "@/hooks/useWorkspace";
import { useViewerStore } from "@/store/viewer";

import { Composer, type ComposerHandle } from "./Composer";
import { ChatWelcome, MessageList } from "./MessageList";
import { SourceViewer } from "./SourceViewer";
import { ThreadList } from "./ThreadList";
import { messagesKey, useAskStream } from "./useAskStream";

export default function ChatPage() {
  const { workspaceId, workspace } = useCurrentWorkspace();
  const { threadId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const wide = useMediaQuery("(min-width: 1024px)");
  const composer = useRef<ComposerHandle>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const [threadsOpen, setThreadsOpen] = useState(false);
  const [documentIds, setDocumentIds] = useState<string[]>([]);
  const citation = useViewerStore((s) => s.citation);
  const closeViewer = useViewerStore((s) => s.close);
  const { draft, ask, stop, clear, streaming } = useAskStream(workspaceId);
  // Thread created for the question being sent: keep the draft across the URL change.
  const creating = useRef<string | null>(null);

  const messages = useQuery({
    queryKey: messagesKey(workspaceId, threadId ?? ""),
    queryFn: () => chatApi.messages(workspaceId, threadId!),
    enabled: Boolean(threadId),
    // Only this tab changes a thread; updates arrive via setQueryData/invalidate.
    staleTime: Infinity,
  });

  // Switching threads closes the viewer and drops any finished draft.
  useEffect(() => {
    closeViewer();
    if (threadId !== creating.current) clear();
    creating.current = null;
  }, [threadId, closeViewer, clear]);

  const send = useCallback(
    async (question: string) => {
      const filters = documentIds.length ? { document_ids: documentIds } : {};
      let id = threadId;
      if (!id) {
        try {
          const thread = await chatApi.createThread(workspaceId);
          id = thread.id;
          client.setQueryData(messagesKey(workspaceId, id), { items: [], total: 0, limit: 200, offset: 0 });
          creating.current = id;
          navigate(`/w/${workspaceId}/chat/${id}`);
        } catch (error) {
          toast.error(errorMessage(error));
          return;
        }
      }
      void ask(id, question, filters);
    },
    [threadId, workspaceId, documentIds, ask, client, navigate],
  );

  // ?new=1 (Ctrl+K, dashboard quick ask, "Ask about this document") is a one-shot
  // command in the URL: consume it once, then remove it.
  const consumed = useRef<URLSearchParams | null>(null);
  useEffect(() => {
    if (!params.get("new")) return;
    // React runs effects twice in development; act on each command only once.
    if (consumed.current === params) return;
    consumed.current = params;
    const q = params.get("q");
    const doc = params.get("doc");
    setParams({}, { replace: true });
    stop();
    clear();
    setDocumentIds(doc ? [doc] : []);
    if (threadId) navigate(`/w/${workspaceId}/chat`, { replace: true });
    if (q) void send(q);
    else setTimeout(() => composer.current?.focus(), 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  // Follow the conversation as it grows.
  const items = messages.data?.items ?? [];
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: draft ? "auto" : "smooth" });
  }, [items.length, draft?.content, draft?.error, draft]);

  const threadList = (
    <ThreadList
      workspaceId={workspaceId}
      activeId={threadId}
      onNavigate={() => setThreadsOpen(false)}
      onNew={() => {
        setThreadsOpen(false);
        navigate(`/w/${workspaceId}/chat?new=1`);
      }}
    />
  );
  const empty = !threadId || (!messages.isLoading && items.length === 0 && !draft);

  return (
    <div className="flex h-full min-h-0">
      {wide && <aside className="w-64 shrink-0 border-r">{threadList}</aside>}

      <section className="flex min-w-0 flex-1 flex-col">
        {!wide && (
          <div className="flex items-center border-b px-2 py-1.5">
            <Button variant="ghost" size="sm" onClick={() => setThreadsOpen(true)}>
              <MessagesSquareIcon /> Conversations
            </Button>
          </div>
        )}
        <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto">
          {threadId && messages.isLoading ? (
            <div className="mx-auto max-w-3xl space-y-4 px-4 py-6">
              <Skeleton className="ml-auto h-10 w-1/2" />
              <Skeleton className="h-24 w-full" />
            </div>
          ) : messages.isError ? (
            <p className="p-6 text-center text-sm text-destructive">{errorMessage(messages.error)}</p>
          ) : empty && !draft ? (
            <ChatWelcome onAsk={(q) => void send(q)} />
          ) : (
            <MessageList
              messages={items}
              draft={draft}
              onAsk={(q) => void send(q)}
              ctx={threadId ? { workspaceId, threadId, canPin: canEdit(workspace) } : null}
            />
          )}
        </div>
        <Composer
          ref={composer}
          workspaceId={workspaceId}
          streaming={streaming}
          documentIds={documentIds}
          onDocumentIdsChange={setDocumentIds}
          onSend={(q) => void send(q)}
          onStop={stop}
        />
      </section>

      {wide && citation && (
        <aside className="w-[45%] max-w-3xl min-w-96 shrink-0 border-l">
          <SourceViewer workspaceId={workspaceId} />
        </aside>
      )}

      {!wide && (
        <>
          <Dialog open={threadsOpen} onOpenChange={setThreadsOpen}>
            <DialogContent side="left" className="p-0">
              <DialogTitle className="sr-only">Conversations</DialogTitle>
              {threadList}
            </DialogContent>
          </Dialog>
          <Dialog open={citation !== null} onOpenChange={(open) => !open && closeViewer()}>
            <DialogContent side="right" className="[&>button:last-child]:hidden">
              <DialogTitle className="sr-only">Source</DialogTitle>
              <SourceViewer workspaceId={workspaceId} />
            </DialogContent>
          </Dialog>
        </>
      )}
    </div>
  );
}
