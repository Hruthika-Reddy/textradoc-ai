import { useQueries, useQuery } from "@tanstack/react-query";
import { ArrowRightIcon, FileTextIcon, MessageSquareIcon, SendIcon, UploadCloudIcon } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";

import { chatApi, documentApi } from "@/api/endpoints";
import { EmptyState } from "@/components/EmptyState";
import { StatusChip } from "@/components/StatusChip";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentUser } from "@/hooks/useAuth";
import { documentsKey } from "@/hooks/useDocumentEvents";
import { useCurrentWorkspace } from "@/hooks/useWorkspace";
import { formatRelative } from "@/lib/utils";
import type { DocumentStatus } from "@/types/api";

const STAT_GROUPS: { label: string; statuses: DocumentStatus[] | null }[] = [
  { label: "Documents", statuses: null },
  { label: "Ready", statuses: ["ready"] },
  { label: "Processing", statuses: ["queued", "parsing", "ocr", "chunking", "embedding"] },
  { label: "Failed", statuses: ["failed"] },
];

// Flattened status list and each group's slice of it (one count query per status).
const STATUS_QUERIES = STAT_GROUPS.flatMap((g) => g.statuses ?? [""]);
const GROUP_SLICES = STAT_GROUPS.map((g, i) => {
  const start = STAT_GROUPS.slice(0, i).reduce((n, prev) => n + (prev.statuses?.length ?? 1), 0);
  return [start, start + (g.statuses?.length ?? 1)] as const;
});

export default function DashboardPage() {
  const { workspaceId, workspace } = useCurrentWorkspace();
  const { data: user } = useCurrentUser();
  const navigate = useNavigate();
  const [question, setQuestion] = useState("");

  const recentDocs = useQuery({
    queryKey: [...documentsKey(workspaceId), { limit: 5 }],
    queryFn: () => documentApi.list(workspaceId, { limit: 5 }),
  });
  // One cheap count query per status (limit=1 returns the total).
  const statusTotals = useQueries({
    queries: STATUS_QUERIES.map((status) => ({
      queryKey: [...documentsKey(workspaceId), { status, limit: 1 }],
      queryFn: () => documentApi.list(workspaceId, { status: status as DocumentStatus | "", limit: 1 }),
    })),
  });
  const threads = useQuery({
    queryKey: ["threads", workspaceId, ""],
    queryFn: () => chatApi.listThreads(workspaceId, "", 5),
  });

  const totals = STAT_GROUPS.map((g, index) => {
    const results = statusTotals.slice(...GROUP_SLICES[index]!);
    return {
      label: g.label,
      value: results.every((r) => r.data) ? results.reduce((sum, r) => sum + (r.data?.total ?? 0), 0) : null,
    };
  });

  const ask = (event: FormEvent) => {
    event.preventDefault();
    if (!question.trim()) return;
    navigate(`/w/${workspaceId}/chat?new=1&q=${encodeURIComponent(question.trim())}`);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Hello, {user?.full_name.split(" ")[0]}</h1>
        <p className="text-sm text-muted-foreground">{workspace?.name ?? "Your workspace"} · ask a question or upload a document</p>
      </div>

      <form onSubmit={ask} className="flex gap-2">
        <Input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask anything about your documents…"
          aria-label="Quick question"
          className="h-11"
        />
        <Button type="submit" size="lg" className="h-11" disabled={!question.trim()}>
          <SendIcon /> Ask
        </Button>
      </form>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {totals.map((t) => (
          <Card key={t.label} className="p-4">
            <p className="text-sm text-muted-foreground">{t.label}</p>
            {t.value === null ? (
              <Skeleton className="mt-2 h-8 w-12" />
            ) : (
              <p className="mt-1 text-3xl font-semibold tabular-nums">{t.value}</p>
            )}
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>Recent documents</CardTitle>
            <Button variant="ghost" size="sm" asChild>
              <Link to={`/w/${workspaceId}/documents`}>
                View all <ArrowRightIcon />
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            {recentDocs.isLoading ? (
              <ListSkeleton />
            ) : recentDocs.data?.items.length ? (
              <ul className="divide-y">
                {recentDocs.data.items.map((doc) => (
                  <li key={doc.id} className="flex items-center gap-3 py-2.5">
                    <FileTextIcon className="size-4 shrink-0 text-muted-foreground" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{doc.title}</p>
                      <p className="text-xs text-muted-foreground">{formatRelative(doc.created_at)}</p>
                    </div>
                    <StatusChip status={doc.status} progress={doc.progress} />
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState
                icon={UploadCloudIcon}
                title="No documents yet"
                description="Upload PDFs, Word files, slides or web pages to start asking questions."
                action={
                  <Button asChild>
                    <Link to={`/w/${workspaceId}/documents`}>Upload documents</Link>
                  </Button>
                }
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>Recent conversations</CardTitle>
            <Button variant="ghost" size="sm" asChild>
              <Link to={`/w/${workspaceId}/chat`}>
                Open chat <ArrowRightIcon />
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            {threads.isLoading ? (
              <ListSkeleton />
            ) : threads.data?.items.length ? (
              <ul className="divide-y">
                {threads.data.items.map((t) => (
                  <li key={t.id}>
                    <Link
                      to={`/w/${workspaceId}/chat/${t.id}`}
                      className="flex items-center gap-3 rounded-md py-2.5 hover:text-primary"
                    >
                      <MessageSquareIcon className="size-4 shrink-0 text-muted-foreground" />
                      <span className="min-w-0 flex-1 truncate text-sm font-medium">{t.title}</span>
                      <span className="text-xs text-muted-foreground">
                        {formatRelative(t.last_message_at ?? t.updated_at)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState icon={MessageSquareIcon} title="No conversations yet" description="Ask a question above to start one." />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function ListSkeleton() {
  return (
    <div className="space-y-3 py-1">
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}
