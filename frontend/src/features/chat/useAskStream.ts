import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { errorMessage } from "@/api/client";
import { chatApi } from "@/api/endpoints";
import { readSSE } from "@/api/sse";
import { speak } from "@/lib/speech";
import { usePreferences } from "@/store/preferences";
import type { Citation, Message, Page, Route, SearchFilters } from "@/types/api";

export type Stage = "understanding" | "retrieving" | "generating" | "checking";

export interface Draft {
  question: string;
  stage: Stage;
  /** Chosen by the server's query router (null until it decides). */
  route: Route | null;
  content: string;
  citations: Citation[];
  error: string | null;
  /** The server saved the question, so it now appears in the message list. */
  persisted: boolean;
}

export const messagesKey = (ws: string, thread: string) => ["messages", ws, thread] as const;

/**
 * Sends a question and follows the answer stream. While streaming, ``draft``
 * holds the partial answer; when it finishes, the saved messages are appended
 * to the thread's cached message list and the draft is cleared.
 */
export function useAskStream(workspaceId: string) {
  const client = useQueryClient();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [streaming, setStreaming] = useState(false);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  const stop = useCallback(() => controller.current?.abort(), []);
  const clear = useCallback(() => setDraft(null), []);

  const ask = useCallback(
    async (threadId: string, question: string, filters: SearchFilters) => {
      controller.current?.abort();
      const abort = new AbortController();
      controller.current = abort;
      let current: Draft = {
        question,
        stage: "understanding",
        route: null,
        content: "",
        citations: [],
        error: null,
        persisted: false,
      };
      const update = (patch: Partial<Draft>) => {
        current = { ...current, ...patch };
        setDraft(current);
      };
      update({});
      setStreaming(true);
      let userMessageId: string | null = null;
      let finished = false;
      try {
        const response = await chatApi.ask(workspaceId, threadId, question, filters, abort.signal);
        for await (const { event, data } of readSSE(response, abort.signal)) {
          const payload = JSON.parse(data);
          if (event === "status") update({ stage: payload.stage, ...(payload.route ? { route: payload.route } : {}) });
          else if (event === "start") {
            userMessageId = payload.user_message_id;
            if (payload.route) update({ route: payload.route });
          }
          else if (event === "token") update({ content: current.content + payload.text, stage: "generating" });
          else if (event === "citations") update({ citations: payload.citations });
          else if (event === "error") update({ error: payload.message });
          else if (event === "done") {
            finished = true;
            const answer: Message = payload.message;
            const asked: Message = {
              ...answer,
              id: userMessageId ?? `local-${answer.id}`,
              role: "user",
              content: question,
              citations: [],
              groundedness_score: null,
              unsupported_claims: [],
              not_found: false,
              suggestions: [],
              model: null,
              provider: null,
              route: null,
              route_details: {},
              cached: false,
              feedback: null,
            };
            if (usePreferences.getState().autoRead) speak(answer.content, answer.language);
            client.setQueryData<Page<Message>>(messagesKey(workspaceId, threadId), (page) =>
              page
                ? {
                    ...page,
                    items: [...page.items.filter((m) => m.id !== asked.id && m.id !== answer.id), asked, answer],
                    total: page.total + 2,
                  }
                : page,
            );
          }
        }
      } catch (error) {
        if (!abort.signal.aborted) update({ error: errorMessage(error) });
      } finally {
        if (controller.current === abort) {
          controller.current = null;
          setStreaming(false);
        }
        void client.invalidateQueries({ queryKey: ["threads", workspaceId] });
        if (finished) setDraft(null);
        else {
          if (!current.error) update({ error: abort.signal.aborted ? "Stopped." : "The answer stream ended unexpectedly." });
          if (userMessageId) {
            // The question was saved (without an answer): show it from the server list.
            update({ persisted: true });
            void client.invalidateQueries({ queryKey: messagesKey(workspaceId, threadId) });
          }
        }
      }
    },
    [client, workspaceId],
  );

  return { draft, ask, stop, clear, streaming };
}
