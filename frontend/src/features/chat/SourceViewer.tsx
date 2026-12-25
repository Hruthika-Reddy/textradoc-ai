import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

import { useQuery } from "@tanstack/react-query";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  DownloadIcon,
  FileTextIcon,
  Loader2Icon,
  XIcon,
  ZoomInIcon,
  ZoomOutIcon,
} from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";

import { documentApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { useShortcut } from "@/hooks/useShortcut";
import { useViewerStore } from "@/store/viewer";
import type { Citation } from "@/types/api";

import { bboxToRect, firstPage, pageLabel } from "./citations";
import { findSnippet } from "./textMatch";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

function useElementWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => entry && setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

function PdfSource({ workspaceId, citation }: { workspaceId: string; citation: Citation }) {
  const [containerRef, containerWidth] = useElementWidth<HTMLDivElement>();
  const [numPages, setNumPages] = useState(0);
  const [page, setPage] = useState(firstPage(citation));
  const [zoom, setZoom] = useState(1);
  const [pageWidthPts, setPageWidthPts] = useState<number | null>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
  const file = useMemo(() => ({ url: documentApi.fileUrl(workspaceId, citation.document_id), withCredentials: true }), [workspaceId, citation.document_id]);

  // A new citation jumps to its page (state adjusted during render, not in an effect).
  const [shownCitation, setShownCitation] = useState(citation);
  if (shownCitation !== citation) {
    setShownCitation(citation);
    setPage(firstPage(citation));
  }

  const renderWidth = Math.max(200, (containerWidth - 32) * zoom);
  const boxes = citation.bboxes.filter((b) => b.page === page);

  useEffect(() => {
    if (pageWidthPts) highlightRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [pageWidthPts, page, citation]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between gap-2 border-b px-3 py-1.5 text-sm">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            <ChevronLeftIcon />
          </Button>
          <span className="tabular-nums">
            {page} / {numPages || "…"}
          </span>
          <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={!numPages || page >= numPages} onClick={() => setPage(page + 1)}>
            <ChevronRightIcon />
          </Button>
        </div>
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Zoom out" disabled={zoom <= 0.5} onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>
            <ZoomOutIcon />
          </Button>
          <span className="w-10 text-center tabular-nums">{Math.round(zoom * 100)}%</span>
          <Button variant="ghost" size="icon-sm" aria-label="Zoom in" disabled={zoom >= 3} onClick={() => setZoom((z) => Math.min(3, z + 0.25))}>
            <ZoomInIcon />
          </Button>
        </div>
      </div>
      <div ref={containerRef} className="min-h-0 flex-1 overflow-auto bg-muted/40 p-4">
        <Document
          file={file}
          onLoadSuccess={(pdf) => setNumPages(pdf.numPages)}
          loading={<ViewerSpinner />}
          error={<p className="p-4 text-sm text-destructive">Could not load this PDF.</p>}
        >
          {containerWidth > 0 && (
            <div className="relative mx-auto w-fit shadow-md">
              <Page
                pageNumber={page}
                width={renderWidth}
                onLoadSuccess={(p) => setPageWidthPts(p.originalWidth)}
                loading={<div style={{ width: renderWidth, height: renderWidth * 1.3 }} className="bg-background" />}
              />
              {pageWidthPts &&
                boxes.map((box, i) => {
                  const rect = bboxToRect(box, pageWidthPts, renderWidth);
                  return (
                    <div
                      key={i}
                      ref={i === 0 ? highlightRef : undefined}
                      className="pointer-events-none absolute z-10 rounded-sm bg-highlight/35 mix-blend-multiply ring-2 ring-highlight dark:mix-blend-normal"
                      style={rect}
                    />
                  );
                })}
            </div>
          )}
        </Document>
      </div>
    </div>
  );
}

function TextSource({ workspaceId, citation }: { workspaceId: string; citation: Citation }) {
  const text = useQuery({
    queryKey: ["document-text", workspaceId, citation.document_id],
    queryFn: () => documentApi.fileText(workspaceId, citation.document_id),
    staleTime: Infinity,
  });
  const markRef = useRef<HTMLElement>(null);
  const range = text.data ? findSnippet(text.data, citation.snippet) : null;
  const start = range?.[0];
  useEffect(() => {
    markRef.current?.scrollIntoView({ block: "center" });
  }, [start, citation]);

  if (text.isLoading) return <ViewerSpinner />;
  if (text.isError || !text.data) return <SnippetSource citation={citation} />;
  const body = text.data;
  return (
    <div className="min-h-0 flex-1 overflow-auto p-4">
      <pre className="font-sans text-sm leading-relaxed whitespace-pre-wrap">
        {range ? (
          <>
            {body.slice(0, range[0])}
            <mark ref={markRef} className="rounded-sm bg-highlight/40 text-foreground ring-2 ring-highlight">
              {body.slice(range[0], range[1])}
            </mark>
            {body.slice(range[1])}
          </>
        ) : (
          body
        )}
      </pre>
    </div>
  );
}

function SnippetSource({ citation }: { citation: Citation }) {
  return (
    <div className="min-h-0 flex-1 overflow-auto p-4">
      {citation.heading_path.length > 0 && (
        <p className="mb-2 text-xs text-muted-foreground">{citation.heading_path.join(" › ")}</p>
      )}
      <blockquote className="rounded-lg border-l-4 border-highlight bg-highlight/10 p-4 text-sm leading-relaxed whitespace-pre-wrap">
        {citation.snippet}
      </blockquote>
      <p className="mt-3 text-xs text-muted-foreground">
        The original {citation.file_type.toUpperCase()} cannot be previewed in the browser; this is the cited passage.
      </p>
    </div>
  );
}

function ViewerSpinner() {
  return (
    <div className="flex flex-1 items-center justify-center p-8">
      <Loader2Icon className="size-5 animate-spin text-muted-foreground" />
    </div>
  );
}

/** Right-hand panel showing the cited passage inside its document. */
export function SourceViewer({ workspaceId }: { workspaceId: string }) {
  const citation = useViewerStore((s) => s.citation);
  const close = useViewerStore((s) => s.close);
  useShortcut("Escape", close, { allowInInputs: false });
  if (!citation) return null;
  const label = pageLabel(citation);

  return (
    <div className="flex h-full min-h-0 flex-col bg-background">
      <div className="flex items-start gap-2 border-b p-3">
        <FileTextIcon className="mt-0.5 size-4 shrink-0 text-primary" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={citation.document_title}>
            <span className="mr-1.5 rounded bg-primary/15 px-1 text-xs font-semibold text-primary">{citation.index}</span>
            {citation.document_title}
          </p>
          <p className="truncate text-xs text-muted-foreground">
            {[label, ...citation.heading_path].filter(Boolean).join(" · ") || citation.file_type.toUpperCase()}
          </p>
        </div>
        <Button variant="ghost" size="icon-sm" asChild>
          <a href={documentApi.fileUrl(workspaceId, citation.document_id)} target="_blank" rel="noreferrer" aria-label="Open original">
            <DownloadIcon />
          </a>
        </Button>
        <Button variant="ghost" size="icon-sm" aria-label="Close source viewer" onClick={close}>
          <XIcon />
        </Button>
      </div>
      {citation.file_type === "pdf" ? (
        <PdfSource key={citation.document_id} workspaceId={workspaceId} citation={citation} />
      ) : citation.file_type === "txt" || citation.file_type === "md" ? (
        <TextSource workspaceId={workspaceId} citation={citation} />
      ) : (
        <SnippetSource citation={citation} />
      )}
    </div>
  );
}
