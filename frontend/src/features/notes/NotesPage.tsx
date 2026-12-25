import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PencilIcon, PinIcon, PinOffIcon, SearchIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { notesApi } from "@/api/endpoints";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentUser } from "@/hooks/useAuth";
import { canEdit, useCurrentWorkspace } from "@/hooks/useWorkspace";
import { formatRelative } from "@/lib/utils";
import { useViewerStore } from "@/store/viewer";
import type { Note } from "@/types/api";

import { AnswerMarkdown } from "../chat/AnswerMarkdown";
import { pageLabel } from "../chat/citations";
import { SourceViewer } from "../chat/SourceViewer";

const PAGE_SIZE = 12;

export default function NotesPage() {
  const { workspaceId, workspace } = useCurrentWorkspace();
  const { data: user } = useCurrentUser();
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Note | null>(null);
  const [text, setText] = useState("");
  const citation = useViewerStore((s) => s.citation);
  const closeViewer = useViewerStore((s) => s.close);

  useEffect(() => {
    const id = setTimeout(() => {
      setQ(search.trim());
      setOffset(0);
    }, 300);
    return () => clearTimeout(id);
  }, [search]);
  useEffect(() => closeViewer, [closeViewer]);

  const notes = useQuery({
    queryKey: ["notes", workspaceId, q, offset],
    queryFn: () => notesApi.list(workspaceId, q, PAGE_SIZE, offset),
    placeholderData: keepPreviousData,
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["notes", workspaceId] });
  const isOwner = workspace?.role === "owner";
  const mayChange = (n: Note) => isOwner || (canEdit(workspace) && n.created_by_id === user?.id);

  const save = useMutation({
    mutationFn: () => notesApi.update(workspaceId, editing!.id, text.trim()),
    onSuccess: () => {
      setEditing(null);
      void refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const unpin = useMutation({
    mutationFn: (id: string) => notesApi.remove(workspaceId, id),
    onSuccess: () => {
      toast.success("Unpinned.");
      void refresh();
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  const total = notes.data?.total ?? 0;
  const items = notes.data?.items ?? [];

  return (
    <div className="flex h-full min-h-0">
      <div className="min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-4xl space-y-5 p-4 sm:p-6">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight">Notes</h1>
              <p className="text-sm text-muted-foreground">Answers pinned by members of this workspace, with their sources. Everyone in the workspace can read them.</p>
            </div>
            <div className="relative w-full sm:w-64">
              <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search notes" aria-label="Search notes" className="pl-8" />
            </div>
          </div>

          {notes.isLoading ? (
            <div className="grid gap-4">
              <Skeleton className="h-40" />
              <Skeleton className="h-40" />
            </div>
          ) : notes.isError ? (
            <p className="text-sm text-destructive">{errorMessage(notes.error)}</p>
          ) : items.length === 0 ? (
            <EmptyState
              icon={PinIcon}
              title={q ? "No notes match your search" : "Nothing pinned yet"}
              description={q ? "Try other words." : "Use the pin button under an answer in Chat to keep it here for the whole team."}
              action={
                !q && (
                  <Button asChild variant="outline">
                    <Link to={`/w/${workspaceId}/chat`}>Open chat</Link>
                  </Button>
                )
              }
            />
          ) : (
            <div className="grid gap-4">
              {items.map((n) => (
                <Card key={n.id}>
                  <CardContent className="space-y-3 pt-5">
                    <div className="flex items-start gap-2">
                      <p className="flex-1 font-medium">{n.question}</p>
                      {mayChange(n) && (
                        <span className="flex shrink-0 gap-0.5">
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="Edit note"
                            onClick={() => {
                              setText(n.note ?? "");
                              setEditing(n);
                            }}
                          >
                            <PencilIcon />
                          </Button>
                          <Button variant="ghost" size="icon-sm" aria-label="Unpin" disabled={unpin.isPending} onClick={() => unpin.mutate(n.id)}>
                            <PinOffIcon />
                          </Button>
                        </span>
                      )}
                    </div>
                    <div className="text-sm">
                      <AnswerMarkdown content={n.answer} citations={n.citations} />
                    </div>
                    {n.citations.length > 0 && (
                      <SourceChips note={n} />
                    )}
                    {n.note && <p className="rounded-md bg-muted px-3 py-2 text-sm whitespace-pre-wrap">{n.note}</p>}
                    <p className="text-xs text-muted-foreground">
                      Pinned by {n.created_by_name ?? "a former member"} · {formatRelative(n.created_at)}
                    </p>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}

          {total > PAGE_SIZE && (
            <div className="flex items-center justify-between text-sm text-muted-foreground">
              <span>
                {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
              </span>
              <span className="flex gap-2">
                <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
                  Previous
                </Button>
                <Button variant="outline" size="sm" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>
                  Next
                </Button>
              </span>
            </div>
          )}
        </div>
      </div>

      <Dialog open={citation !== null} onOpenChange={(open) => !open && closeViewer()}>
        <DialogContent side="right" className="[&>button:last-child]:hidden">
          <DialogTitle className="sr-only">Source</DialogTitle>
          <SourceViewer workspaceId={workspaceId} />
        </DialogContent>
      </Dialog>

      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Note for the team</DialogTitle>
          </DialogHeader>
          <Textarea aria-label="Note" rows={4} maxLength={2000} value={text} autoFocus onChange={(e) => setText(e.target.value)} placeholder="Why this answer matters, caveats, follow-ups…" />
          <DialogFooter>
            <Button variant="ghost" onClick={() => setEditing(null)}>
              Cancel
            </Button>
            <Button disabled={save.isPending} onClick={() => save.mutate()}>
              Save
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function SourceChips({ note }: { note: Note }) {
  const open = useViewerStore((s) => s.open);
  return (
    <div className="flex flex-wrap gap-1.5">
      {note.citations.map((c) => (
        <button
          key={c.chunk_id}
          type="button"
          onClick={() => open(c)}
          className="flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-xs transition-colors hover:bg-accent"
        >
          <span className="font-semibold text-primary">{c.index}</span>
          <span className="truncate">{c.document_title}</span>
          {pageLabel(c) && <span className="shrink-0 text-muted-foreground">{pageLabel(c)}</span>}
        </button>
      ))}
    </div>
  );
}
