import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  FileDownIcon,
  MessageSquarePlusIcon,
  MoreHorizontalIcon,
  PencilIcon,
  PrinterIcon,
  SearchIcon,
  Trash2Icon,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { chatApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { cn, formatRelative } from "@/lib/utils";
import type { Thread } from "@/types/api";

export function ThreadList({
  workspaceId,
  activeId,
  onNew,
  onNavigate,
}: {
  workspaceId: string;
  activeId: string | undefined;
  onNew: () => void;
  onNavigate?: () => void;
}) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [renaming, setRenaming] = useState<Thread | null>(null);
  const [title, setTitle] = useState("");

  useEffect(() => {
    const id = setTimeout(() => setQ(search.trim()), 300);
    return () => clearTimeout(id);
  }, [search]);

  const threads = useQuery({
    queryKey: ["threads", workspaceId, q],
    queryFn: () => chatApi.listThreads(workspaceId, q),
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["threads", workspaceId] });

  const rename = useMutation({
    mutationFn: () => chatApi.renameThread(workspaceId, renaming!.id, title.trim()),
    onSuccess: () => setRenaming(null),
    onError: (e) => toast.error(errorMessage(e)),
    onSettled: refresh,
  });
  const remove = useMutation({
    mutationFn: (t: Thread) => chatApi.deleteThread(workspaceId, t.id),
    onSuccess: (_, t) => {
      toast.success("Conversation deleted.");
      if (t.id === activeId) navigate(`/w/${workspaceId}/chat`, { replace: true });
    },
    onError: (e) => toast.error(errorMessage(e)),
    onSettled: refresh,
  });

  const submitRename = (event: FormEvent) => {
    event.preventDefault();
    if (title.trim()) rename.mutate();
  };

  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b p-3">
        <Button className="w-full justify-start" onClick={onNew}>
          <MessageSquarePlusIcon /> New conversation
        </Button>
        <div className="relative">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search conversations"
            aria-label="Search conversations"
            className="h-8 pl-8"
          />
        </div>
      </div>
      <nav className="flex-1 overflow-y-auto p-2" aria-label="Conversations">
        {threads.isLoading ? (
          <div className="space-y-2 p-1">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        ) : !threads.data?.items.length ? (
          <p className="px-3 py-6 text-center text-sm text-muted-foreground">
            {q ? "No conversations match." : "No conversations yet."}
          </p>
        ) : (
          threads.data.items.map((t) => (
            <div key={t.id} className="group relative">
              <NavLink
                to={`/w/${workspaceId}/chat/${t.id}`}
                onClick={onNavigate}
                className={cn(
                  "block rounded-md px-3 py-2 pr-9 text-sm hover:bg-accent",
                  t.id === activeId && "bg-accent font-medium text-accent-foreground",
                )}
              >
                <span className="block truncate">{t.title}</span>
                <span className="block text-xs text-muted-foreground">{formatRelative(t.last_message_at ?? t.updated_at)}</span>
              </NavLink>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Actions for ${t.title}`}
                    className="absolute top-1/2 right-1 -translate-y-1/2 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100"
                  >
                    <MoreHorizontalIcon />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem
                    onSelect={() => {
                      setTitle(t.title);
                      setRenaming(t);
                    }}
                  >
                    <PencilIcon /> Rename
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onSelect={() =>
                      void chatApi.exportMarkdown(workspaceId, t.id).catch((e: unknown) => toast.error(errorMessage(e)))
                    }
                  >
                    <FileDownIcon /> Download Markdown
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => window.open(`/w/${workspaceId}/chat/${t.id}/print`, "_blank", "noopener")}>
                    <PrinterIcon /> Print / save as PDF
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem destructive onSelect={() => remove.mutate(t)}>
                    <Trash2Icon /> Delete
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          ))
        )}
      </nav>

      <Dialog open={renaming !== null} onOpenChange={(open) => !open && setRenaming(null)}>
        <DialogContent>
          <form onSubmit={submitRename} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Rename conversation</DialogTitle>
            </DialogHeader>
            <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} autoFocus aria-label="Title" />
            <DialogFooter>
              <Button type="submit" disabled={!title.trim() || rename.isPending}>
                Save
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
