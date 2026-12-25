import { useQuery } from "@tanstack/react-query";
import { ArrowLeftIcon, PrinterIcon } from "lucide-react";
import { useEffect } from "react";
import { Link, useParams } from "react-router";

import { errorMessage } from "@/api/client";
import { chatApi } from "@/api/endpoints";
import { FullPageSpinner } from "@/components/FullPageSpinner";
import { Button } from "@/components/ui/button";
import type { Message } from "@/types/api";

import { AnswerMarkdown } from "./AnswerMarkdown";
import { pageLabel } from "./citations";

/**
 * Printable transcript of one conversation. The browser's "Save as PDF" turns it into a
 * PDF, which renders every script with the system fonts — no PDF library needed.
 */
export default function ChatPrintPage() {
  const { workspaceId = "", threadId = "" } = useParams();
  const thread = useQuery({ queryKey: ["thread", workspaceId, threadId], queryFn: () => chatApi.getThread(workspaceId, threadId) });
  const messages = useQuery({
    queryKey: ["print-messages", workspaceId, threadId],
    queryFn: () => chatApi.messages(workspaceId, threadId),
  });
  const ready = thread.isSuccess && messages.isSuccess;

  useEffect(() => {
    if (!ready) return;
    const previous = document.title;
    // The title becomes the suggested PDF file name.
    document.title = thread.data.title;
    // Let fonts and layout settle before opening the print dialog.
    const id = setTimeout(() => window.print(), 400);
    return () => {
      clearTimeout(id);
      document.title = previous;
    };
  }, [ready, thread.data?.title]);

  if (thread.isError || messages.isError)
    return <p className="p-8 text-center text-destructive">{errorMessage(thread.error ?? messages.error)}</p>;
  if (!ready) return <FullPageSpinner />;

  return (
    <div className="mx-auto max-w-3xl bg-background p-8 text-foreground print:max-w-none print:p-0">
      <div className="no-print mb-6 flex items-center gap-2">
        <Button variant="ghost" size="sm" asChild>
          <Link to={`/w/${workspaceId}/chat/${threadId}`}>
            <ArrowLeftIcon /> Back to chat
          </Link>
        </Button>
        <Button size="sm" className="ml-auto" onClick={() => window.print()}>
          <PrinterIcon /> Print / save as PDF
        </Button>
      </div>
      <header className="mb-6 border-b pb-4">
        <h1 className="text-2xl font-semibold">{thread.data.title}</h1>
        <p className="text-sm text-muted-foreground">
          TextraDoc AI conversation · exported {new Date().toLocaleString()}
        </p>
      </header>
      <div className="space-y-6">
        {messages.data.items.map((m) => (m.role === "user" ? <Question key={m.id} message={m} /> : m.role === "assistant" ? <Answer key={m.id} message={m} /> : null))}
      </div>
    </div>
  );
}

function Question({ message }: { message: Message }) {
  return (
    <section className="print-break-avoid">
      <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Question</p>
      <p className="mt-1 font-medium whitespace-pre-wrap">{message.content}</p>
    </section>
  );
}

function Answer({ message }: { message: Message }) {
  return (
    <section className="space-y-2 border-l-2 border-primary/40 pl-4">
      <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Answer</p>
      <AnswerMarkdown content={message.content} citations={message.citations} />
      {message.citations.length > 0 && (
        <ol className="print-break-avoid space-y-0.5 text-xs text-muted-foreground">
          {message.citations.map((c) => (
            <li key={c.chunk_id}>
              [{c.index}] {c.document_title}
              {pageLabel(c) ? `, ${pageLabel(c)}` : ""}
            </li>
          ))}
        </ol>
      )}
      {message.groundedness_score !== null && (
        <p className="text-xs text-muted-foreground">Grounded: {Math.round(message.groundedness_score * 100)}%</p>
      )}
    </section>
  );
}
