import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LinkIcon, Loader2Icon, UploadCloudIcon } from "lucide-react";
import { type DragEvent, type FormEvent, useRef, useState } from "react";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { documentApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { documentsKey } from "@/hooks/useDocumentEvents";
import { cn } from "@/lib/utils";
import type { UploadResult } from "@/types/api";

import { ACCEPTED_EXTENSIONS, MAX_FILE_MB, MAX_FILES, partitionFiles } from "./uploads";

function reportResults(results: UploadResult[]): void {
  const duplicates = results.filter((r) => r.duplicate);
  const added = results.length - duplicates.length;
  if (added) toast.success(`${added} document${added > 1 ? "s" : ""} uploaded — processing started.`);
  if (duplicates.length)
    toast.info(`Already in this workspace: ${duplicates.map((d) => d.document.title).join(", ")}`);
}

export function UploadPanel({ workspaceId }: { workspaceId: string }) {
  const client = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);

  const upload = useMutation({
    mutationFn: (files: File[]) => documentApi.upload(workspaceId, files, setProgress),
    onSuccess: reportResults,
    onError: (error) => toast.error(errorMessage(error)),
    onSettled: () => {
      setProgress(null);
      void client.invalidateQueries({ queryKey: documentsKey(workspaceId) });
    },
  });

  const start = (list: FileList | null) => {
    if (!list?.length || upload.isPending) return;
    const { accepted, rejected } = partitionFiles(Array.from(list));
    for (const r of rejected) toast.error(`${r.name}: ${r.reason}`);
    if (accepted.length) {
      setProgress(0);
      upload.mutate(accepted);
    }
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    start(event.dataTransfer.files);
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={cn(
        "flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed p-6 text-center transition-colors",
        dragging ? "border-primary bg-primary/5" : "border-border",
      )}
    >
      <input
        ref={inputRef}
        type="file"
        multiple
        hidden
        accept={ACCEPTED_EXTENSIONS.join(",")}
        onChange={(e) => {
          start(e.target.files);
          e.target.value = "";
        }}
      />
      {progress !== null ? (
        <div className="w-full max-w-sm space-y-2" role="status">
          <p className="flex items-center justify-center gap-2 text-sm font-medium">
            <Loader2Icon className="size-4 animate-spin" />
            {progress < 1 ? `Uploading… ${Math.round(progress * 100)}%` : "Saving…"}
          </p>
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div className="h-full bg-primary transition-[width]" style={{ width: `${Math.round(progress * 100)}%` }} />
          </div>
        </div>
      ) : (
        <>
          <UploadCloudIcon className="size-8 text-muted-foreground" />
          <div>
            <p className="font-medium">Drop files here or browse</p>
            <p className="text-xs text-muted-foreground">
              PDF, DOCX, PPTX, TXT, MD, CSV · up to {MAX_FILE_MB} MB each · {MAX_FILES} files at a time
            </p>
          </div>
          <div className="flex gap-2">
            <Button onClick={() => inputRef.current?.click()}>
              <UploadCloudIcon /> Choose files
            </Button>
            <ImportUrlDialog workspaceId={workspaceId} />
          </div>
        </>
      )}
    </div>
  );
}

function ImportUrlDialog({ workspaceId }: { workspaceId: string }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("");
  const importUrl = useMutation({
    mutationFn: () => documentApi.importUrl(workspaceId, url.trim()),
    onSuccess: (result) => {
      reportResults([result]);
      setOpen(false);
      setUrl("");
      void client.invalidateQueries({ queryKey: documentsKey(workspaceId) });
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (url.trim()) importUrl.mutate();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) importUrl.reset();
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline">
          <LinkIcon /> Import URL
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Import a web page</DialogTitle>
            <DialogDescription>The page&apos;s main text is extracted and indexed like a document.</DialogDescription>
          </DialogHeader>
          <Input
            type="url"
            required
            autoFocus
            placeholder="https://example.com/article"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            aria-label="Page URL"
          />
          {importUrl.error && <p className="text-sm text-destructive">{errorMessage(importUrl.error)}</p>}
          <DialogFooter>
            <Button type="submit" disabled={importUrl.isPending || !url.trim()}>
              {importUrl.isPending && <Loader2Icon className="animate-spin" />}
              Import
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
