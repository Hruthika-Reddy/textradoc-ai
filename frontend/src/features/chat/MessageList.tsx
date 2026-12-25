import {
  AlertTriangleIcon,
  BookOpenIcon,
  ClipboardCheckIcon,
  CopyIcon,
  FileSearchIcon,
  LightbulbIcon,
  Loader2Icon,
  SearchXIcon,
  ZapIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
} from "lucide-react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { useViewerStore } from "@/store/viewer";
import type { Citation, Message } from "@/types/api";

import { AnswerMarkdown } from "./AnswerMarkdown";
import { FeedbackButtons, type MessageContext, PinButton } from "./MessageActions";
import { pageLabel } from "./citations";
import { RouteBadge, RouteDetails } from "./RouteInfo";
import { ROUTE_STAGE } from "./routeStages";
import { SpeakButton } from "./SpeakButton";
import type { Draft, Stage } from "./useAskStream";

const STAGE_LABELS: Record<Stage, string> = {
  understanding: "Understanding your question…",
  retrieving: "Searching your documents…",
  generating: "Writing the answer…",
  checking: "Checking the answer against the sources…",
};

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm whitespace-pre-wrap text-primary-foreground">
        {text}
      </div>
    </div>
  );
}

export function GroundednessBadge({ score }: { score: number | null }) {
  if (score === null) return null;
  const pct = Math.round(score * 100);
  if (score >= 0.8)
    return (
      <Tooltip content="Share of sentences supported by the cited sources.">
        <Badge variant="success">
          <ShieldCheckIcon /> {pct}% grounded
        </Badge>
      </Tooltip>
    );
  return (
    <Tooltip content="Some sentences could not be verified against the sources.">
      <Badge variant={score >= 0.5 ? "warning" : "destructive"}>
        <ShieldAlertIcon /> {pct}% grounded
      </Badge>
    </Tooltip>
  );
}

function SourcesList({ citations }: { citations: Citation[] }) {
  const open = useViewerStore((s) => s.open);
  const activeId = useViewerStore((s) => s.citation?.chunk_id);
  if (!citations.length) return null;
  return (
    <div className="mt-3 flex flex-wrap gap-1.5">
      {citations.map((c) => (
        <button
          key={c.chunk_id}
          type="button"
          onClick={() => open(c)}
          className={cn(
            "flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs transition-colors hover:bg-accent",
            activeId === c.chunk_id && "border-primary bg-primary/10",
          )}
        >
          <span className="font-semibold text-primary">{c.index}</span>
          <span className="truncate">{c.document_title}</span>
          {pageLabel(c) && <span className="shrink-0 text-muted-foreground">{pageLabel(c)}</span>}
        </button>
      ))}
    </div>
  );
}

/** Follow-ups: a simpler explanation, or a practice test on the cited material. */
function FollowUpActions({ message, onAsk }: { message: Message; onAsk: (q: string) => void }) {
  const { workspaceId = "" } = useParams();
  const navigate = useNavigate();
  if (message.not_found) return null;
  const documentIds = [...new Set(message.citations.map((c) => c.document_id))];
  return (
    <div className="flex flex-wrap gap-1.5">
      <Button
        variant="outline"
        size="sm"
        onClick={() => onAsk("Explain that again in simpler words, with one easy example.")}
      >
        <LightbulbIcon /> Explain simpler
      </Button>
      {documentIds.length > 0 && (
        <Button
          variant="outline"
          size="sm"
          onClick={() => navigate(`/w/${workspaceId}/practice?docs=${documentIds.join(",")}`)}
        >
          <ClipboardCheckIcon /> Practice this
        </Button>
      )}
    </div>
  );
}

function AssistantMessage({ message, onAsk, ctx }: { message: Message; onAsk: (q: string) => void; ctx: MessageContext | null }) {
  return (
    <div className="group space-y-2">
      {message.not_found ? (
        <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm">
          <SearchXIcon className="mt-0.5 size-4 shrink-0 text-warning" />
          <AnswerMarkdown content={message.content} citations={message.citations} />
        </div>
      ) : (
        <AnswerMarkdown content={message.content} citations={message.citations} />
      )}
      <SourcesList citations={message.citations} />
      <FollowUpActions message={message} onAsk={onAsk} />
      <RouteDetails route={message.route} details={message.route_details} />

      {message.unsupported_claims.length > 0 && (
        <details className="rounded-lg border border-warning/40 bg-warning/5 p-3 text-sm">
          <summary className="flex cursor-pointer items-center gap-2 font-medium">
            <AlertTriangleIcon className="size-4 text-warning" />
            {message.unsupported_claims.length} statement{message.unsupported_claims.length > 1 ? "s" : ""} not found in the sources
          </summary>
          <ul className="mt-2 list-disc space-y-1 pl-6 text-muted-foreground">
            {message.unsupported_claims.map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </details>
      )}

      {message.suggestions.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs font-medium text-muted-foreground">Try asking</p>
          <div className="flex flex-wrap gap-1.5">
            {message.suggestions.map((s) => (
              <Button key={s} variant="outline" size="sm" className="h-auto py-1.5 text-left whitespace-normal" onClick={() => onAsk(s)}>
                {s}
              </Button>
            ))}
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {message.cached && (
          <Tooltip content="Replayed from an earlier answer to a near-identical question. The documents have not changed since.">
            <Badge variant="secondary">
              <ZapIcon /> Instant answer
            </Badge>
          </Tooltip>
        )}
        <RouteBadge route={message.route} />
        <GroundednessBadge score={message.groundedness_score} />
        {message.model && <span>{message.model}</span>}
        {message.latency_ms != null && <span>· {(message.latency_ms / 1000).toFixed(1)}s</span>}
        {!message.not_found && <SpeakButton text={message.content} language={message.language} />}
        <Button
          variant="ghost"
          size="icon-sm"
          className="opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100"
          aria-label="Copy answer"
          onClick={() => void navigator.clipboard.writeText(message.content).then(() => toast.success("Copied."))}
        >
          <CopyIcon />
        </Button>
        {ctx && (
          <span className="ml-auto flex items-center gap-0.5">
            <FeedbackButtons message={message} ctx={ctx} />
            <PinButton message={message} ctx={ctx} />
          </span>
        )}
      </div>
    </div>
  );
}

function DraftMessage({ draft }: { draft: Draft }) {
  return (
    <>
      {!draft.persisted && <UserBubble text={draft.question} />}
      <div className="space-y-2" aria-live="polite">
        {draft.content ? (
          <div className={cn(!draft.error && "streaming-caret")}>
            <AnswerMarkdown content={draft.content} citations={draft.citations} />
          </div>
        ) : (
          !draft.error && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2Icon className="size-4 animate-spin" />
              {(draft.stage === "retrieving" && draft.route && ROUTE_STAGE[draft.route]) || STAGE_LABELS[draft.stage]}
              <RouteBadge route={draft.route} />
            </p>
          )
        )}
        {draft.content && !draft.error && draft.stage === "checking" && (
          <p className="flex items-center gap-2 text-xs text-muted-foreground">
            <Loader2Icon className="size-3 animate-spin" /> {STAGE_LABELS.checking}
          </p>
        )}
        <SourcesList citations={draft.citations} />
        {draft.error && (
          <p role="alert" className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
            <AlertTriangleIcon className="mt-0.5 size-4 shrink-0" />
            {draft.error}
          </p>
        )}
      </div>
    </>
  );
}

export function MessageList({
  messages,
  draft,
  onAsk,
  ctx = null,
}: {
  messages: Message[];
  draft: Draft | null;
  onAsk: (q: string) => void;
  /** Enables feedback and pinning; omitted for read-only renderings. */
  ctx?: MessageContext | null;
}) {
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-6">
      {messages.map((m) =>
        m.role === "user" ? (
          <UserBubble key={m.id} text={m.content} />
        ) : m.role === "assistant" ? (
          <AssistantMessage key={m.id} message={m} onAsk={onAsk} ctx={ctx} />
        ) : null,
      )}
      {draft && <DraftMessage draft={draft} />}
    </div>
  );
}

export function ChatWelcome({ onAsk }: { onAsk: (q: string) => void }) {
  const examples = [
    "Summarise the key points of my documents",
    "What are the main topics covered?",
    "List the important dates and numbers",
  ];
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center gap-4 px-6 py-16 text-center">
      <div className="rounded-full bg-accent p-3 text-accent-foreground">
        <FileSearchIcon className="size-6" />
      </div>
      <div>
        <h2 className="text-lg font-semibold">Ask anything about your documents</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Answers come only from your documents. Click a number to open the exact page.
        </p>
      </div>
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:justify-center">
        {examples.map((q) => (
          <Button key={q} variant="outline" size="sm" onClick={() => onAsk(q)}>
            <BookOpenIcon /> {q}
          </Button>
        ))}
      </div>
    </div>
  );
}
