import { useMutation, useQueryClient } from "@tanstack/react-query";
import { PinIcon, ThumbsDownIcon, ThumbsUpIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ApiError, errorMessage } from "@/api/client";
import { chatApi, notesApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/input";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import type { FeedbackItem, Message, Page } from "@/types/api";

import { messagesKey } from "./useAskStream";

export interface MessageContext {
  workspaceId: string;
  threadId: string;
  /** Editors and owners can pin answers to the Notes board. */
  canPin: boolean;
}

/** Thumbs up/down (with an optional comment) for one answer. */
export function FeedbackButtons({ message, ctx }: { message: Message; ctx: MessageContext }) {
  const client = useQueryClient();
  const [commenting, setCommenting] = useState(false);
  const [comment, setComment] = useState("");
  const current = message.feedback?.rating ?? null;

  const store = (feedback: FeedbackItem | null) =>
    client.setQueryData<Page<Message>>(messagesKey(ctx.workspaceId, ctx.threadId), (page) =>
      page ? { ...page, items: page.items.map((m) => (m.id === message.id ? { ...m, feedback } : m)) } : page,
    );

  const save = useMutation({
    mutationFn: ({ rating, text }: { rating: 1 | -1 | null; text?: string }) =>
      rating === null
        ? chatApi.clearFeedback(ctx.workspaceId, ctx.threadId, message.id).then(() => null)
        : chatApi.setFeedback(ctx.workspaceId, ctx.threadId, message.id, rating, text),
    onSuccess: (feedback) => {
      store(feedback);
      if (feedback?.comment) toast.success("Thanks — your feedback was saved.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const rate = (rating: 1 | -1) => {
    if (current === rating) return save.mutate({ rating: null });
    save.mutate({ rating });
    if (rating === -1) {
      setComment("");
      setCommenting(true);
    }
  };

  return (
    <>
      <Tooltip content={current === 1 ? "Remove rating" : "Helpful"}>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Helpful answer"
          aria-pressed={current === 1}
          disabled={save.isPending}
          className={cn(current === 1 && "text-success")}
          onClick={() => rate(1)}
        >
          <ThumbsUpIcon className={cn(current === 1 && "fill-current")} />
        </Button>
      </Tooltip>
      <Tooltip content={current === -1 ? "Remove rating" : "Not helpful"}>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Unhelpful answer"
          aria-pressed={current === -1}
          disabled={save.isPending}
          className={cn(current === -1 && "text-destructive")}
          onClick={() => rate(-1)}
        >
          <ThumbsDownIcon className={cn(current === -1 && "fill-current")} />
        </Button>
      </Tooltip>
      <Dialog open={commenting} onOpenChange={setCommenting}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>What was wrong with this answer?</DialogTitle>
            <DialogDescription>Optional. Comments are stored with the rating and used to evaluate answer quality.</DialogDescription>
          </DialogHeader>
          <Textarea
            aria-label="Feedback comment"
            rows={3}
            maxLength={2000}
            value={comment}
            autoFocus
            placeholder="e.g. It cited the wrong policy, or missed the 2024 update."
            onChange={(e) => setComment(e.target.value)}
          />
          <DialogFooter>
            <Button variant="ghost" onClick={() => setCommenting(false)}>
              Skip
            </Button>
            <Button
              disabled={!comment.trim() || save.isPending}
              onClick={() => {
                save.mutate({ rating: -1, text: comment.trim() });
                setCommenting(false);
              }}
            >
              Send
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Save an answer to the workspace's Notes board. */
export function PinButton({ message, ctx }: { message: Message; ctx: MessageContext }) {
  const client = useQueryClient();
  const pin = useMutation({
    mutationFn: () => notesApi.pin(ctx.workspaceId, ctx.threadId, message.id),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["notes", ctx.workspaceId] });
      toast.success("Pinned to the Notes board.");
    },
    onError: (error) =>
      error instanceof ApiError && error.status === 409
        ? toast.info("This answer is already on the Notes board.")
        : toast.error(errorMessage(error)),
  });
  if (!ctx.canPin) return null;
  return (
    <Tooltip content="Pin to Notes">
      <Button variant="ghost" size="icon-sm" aria-label="Pin to Notes" disabled={pin.isPending} onClick={() => pin.mutate()}>
        <PinIcon />
      </Button>
    </Tooltip>
  );
}
