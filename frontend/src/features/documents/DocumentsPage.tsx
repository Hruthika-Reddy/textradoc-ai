import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  FileIcon,
  FileSpreadsheetIcon,
  FileTextIcon,
  GlobeIcon,
  MessageSquareIcon,
  SparklesIcon,
  MoreHorizontalIcon,
  PresentationIcon,
  RefreshCwIcon,
  SearchIcon,
  Trash2Icon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { documentApi } from "@/api/endpoints";
import { EmptyState } from "@/components/EmptyState";
import { StatusChip } from "@/components/StatusChip";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip } from "@/components/ui/tooltip";
import { documentsKey } from "@/hooks/useDocumentEvents";
import { canEdit, useCurrentWorkspace } from "@/hooks/useWorkspace";
import { formatBytes, formatRelative } from "@/lib/utils";
import type { DocumentItem, DocumentStatus, FileType } from "@/types/api";

import { UploadPanel } from "./UploadPanel";

const PAGE_SIZE = 20;
const PROCESSING: DocumentStatus[] = ["queued", "parsing", "ocr", "chunking", "embedding"];

const TYPE_ICONS: Record<FileType, typeof FileIcon> = {
  pdf: FileTextIcon,
  docx: FileTextIcon,
  pptx: PresentationIcon,
  txt: FileIcon,
  md: FileIcon,
  csv: FileSpreadsheetIcon,
  url: GlobeIcon,
};

function useDebounced<T>(value: T, ms = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

export default function DocumentsPage() {
  const { workspaceId, workspace } = useCurrentWorkspace();
  const editable = canEdit(workspace);
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<DocumentStatus | "">("");
  const [fileType, setFileType] = useState<FileType | "">("");
  const [paging, setPaging] = useState({ filters: "", page: 0 });
  const [toDelete, setToDelete] = useState<DocumentItem | null>(null);
  const q = useDebounced(search.trim());

  // A new search or filter starts again at the first page.
  const filterKey = `${q}|${status}|${fileType}`;
  const page = paging.filters === filterKey ? paging.page : 0;
  const setPage = (next: number) => setPaging({ filters: filterKey, page: next });

  const params = { q, status, file_type: fileType, limit: PAGE_SIZE, offset: page * PAGE_SIZE };
  const docs = useQuery({
    queryKey: [...documentsKey(workspaceId), params],
    queryFn: () => documentApi.list(workspaceId, params),
    placeholderData: keepPreviousData,
  });

  const invalidate = () => client.invalidateQueries({ queryKey: documentsKey(workspaceId) });
  const reprocess = useMutation({
    mutationFn: (doc: DocumentItem) => documentApi.reprocess(workspaceId, doc.id),
    onSuccess: (doc) => toast.success(`Reprocessing “${doc.title}”.`),
    onError: (error) => toast.error(errorMessage(error)),
    onSettled: invalidate,
  });
  const remove = useMutation({
    mutationFn: (doc: DocumentItem) => documentApi.remove(workspaceId, doc.id),
    onSuccess: (_, doc) => toast.success(`Deleted “${doc.title}”.`),
    onError: (error) => toast.error(errorMessage(error)),
    onSettled: () => {
      setToDelete(null);
      void invalidate();
    },
  });

  const total = docs.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = Boolean(q || status || fileType);

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
        <p className="text-sm text-muted-foreground">
          {/* Say nothing about access until the role has loaded. */}
          {!workspace
            ? " "
            : editable
              ? "Upload files or import web pages. Answers come from these documents."
              : "You can read this workspace's documents, but only editors can add to them."}
        </p>
      </div>

      {editable && <UploadPanel workspaceId={workspaceId} />}

      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by title…"
            className="pl-9"
            aria-label="Search documents"
          />
        </div>
        <Select value={status} onChange={(e) => setStatus(e.target.value as DocumentStatus | "")} aria-label="Filter by status" className="sm:w-40">
          <option value="">All statuses</option>
          <option value="ready">Ready</option>
          {PROCESSING.map((s) => (
            <option key={s} value={s} className="capitalize">
              {s[0]!.toUpperCase() + s.slice(1)}
            </option>
          ))}
          <option value="failed">Failed</option>
        </Select>
        <Select value={fileType} onChange={(e) => setFileType(e.target.value as FileType | "")} aria-label="Filter by type" className="sm:w-36">
          <option value="">All types</option>
          {(["pdf", "docx", "pptx", "txt", "md", "csv", "url"] as FileType[]).map((t) => (
            <option key={t} value={t}>
              {t.toUpperCase()}
            </option>
          ))}
        </Select>
      </div>

      <div className="overflow-hidden rounded-xl border">
        {docs.isLoading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-12 w-full" />
            ))}
          </div>
        ) : docs.isError ? (
          <p className="p-6 text-sm text-destructive">{errorMessage(docs.error)}</p>
        ) : !docs.data?.items.length ? (
          <EmptyState
            icon={filtered ? SearchIcon : FileTextIcon}
            title={filtered ? "No matching documents" : "No documents yet"}
            description={filtered ? "Try a different search or filter." : "Upload a PDF, Word, PowerPoint, text or CSV file, or import a web page, to get started."}
          />
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5 font-medium">Name</th>
                <th className="hidden px-4 py-2.5 font-medium md:table-cell">Size</th>
                <th className="hidden px-4 py-2.5 font-medium sm:table-cell">Added</th>
                <th className="px-4 py-2.5 font-medium">Status</th>
                <th className="w-12 px-2 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {docs.data.items.map((doc) => {
                const Icon = TYPE_ICONS[doc.file_type];
                return (
                  <tr key={doc.id} className="hover:bg-muted/30">
                    <td className="max-w-0 px-4 py-3">
                      <div className="flex items-center gap-3">
                        <Icon className="size-4 shrink-0 text-muted-foreground" />
                        <div className="min-w-0">
                          <p className="truncate font-medium" title={doc.title}>
                            {doc.title}
                          </p>
                          <p className="truncate text-xs text-muted-foreground">
                            {doc.file_type.toUpperCase()}
                            {doc.page_count ? ` · ${doc.page_count} page${doc.page_count > 1 ? "s" : ""}` : ""}
                            {doc.language ? ` · ${doc.language}` : ""}
                            {doc.source_url ? ` · ${doc.source_url}` : ""}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="hidden px-4 py-3 whitespace-nowrap text-muted-foreground md:table-cell">
                      {formatBytes(doc.size_bytes)}
                    </td>
                    <td className="hidden px-4 py-3 whitespace-nowrap text-muted-foreground sm:table-cell">
                      {formatRelative(doc.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      {doc.status === "failed" && doc.error_message ? (
                        <Tooltip content={doc.error_message}>
                          <span>
                            <StatusChip status={doc.status} />
                          </span>
                        </Tooltip>
                      ) : doc.warnings.length > 0 && doc.status === "ready" ? (
                        <Tooltip content={doc.warnings.join(" ")}>
                          <span>
                            <StatusChip status={doc.status} />
                          </span>
                        </Tooltip>
                      ) : (
                        <StatusChip status={doc.status} progress={doc.progress} />
                      )}
                    </td>
                    <td className="px-2 py-3">
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button variant="ghost" size="icon-sm" aria-label={`Actions for ${doc.title}`}>
                            <MoreHorizontalIcon />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem disabled={doc.status !== "ready"} asChild>
                            <Link to={`/w/${workspaceId}/chat?new=1&doc=${doc.id}`}>
                              <MessageSquareIcon /> Ask about this
                            </Link>
                          </DropdownMenuItem>
                          <DropdownMenuItem disabled={doc.status !== "ready"} asChild>
                            <Link to={`/w/${workspaceId}/insights/overview?doc=${doc.id}`}>
                              <SparklesIcon /> Insights
                            </Link>
                          </DropdownMenuItem>
                          {editable && (
                            <>
                              <DropdownMenuItem
                                disabled={PROCESSING.includes(doc.status)}
                                onSelect={() => reprocess.mutate(doc)}
                              >
                                <RefreshCwIcon /> Reprocess
                              </DropdownMenuItem>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem destructive onSelect={() => setToDelete(doc)}>
                                <Trash2Icon /> Delete
                              </DropdownMenuItem>
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {total > PAGE_SIZE && (
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            {page * PAGE_SIZE + 1}–{Math.min(total, (page + 1) * PAGE_SIZE)} of {total}
          </span>
          <div className="flex gap-1">
            <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={page === 0} onClick={() => setPage(page - 1)}>
              <ChevronLeftIcon />
            </Button>
            <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
              <ChevronRightIcon />
            </Button>
          </div>
        </div>
      )}

      <Dialog open={toDelete !== null} onOpenChange={(open) => !open && setToDelete(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete document?</DialogTitle>
            <DialogDescription>
              “{toDelete?.title}” will be removed from search and chat. Existing answers keep their text, but its
              citations will no longer open.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setToDelete(null)}>
              Cancel
            </Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => toDelete && remove.mutate(toDelete)}>
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
