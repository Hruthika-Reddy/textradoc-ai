import { memo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { useViewerStore } from "@/store/viewer";
import type { Citation } from "@/types/api";

import { citationIndex, linkCitations, pageLabel } from "./citations";

export function CitationChip({ citation, number }: { citation: Citation | undefined; number: number }) {
  const open = useViewerStore((s) => s.open);
  const active = useViewerStore((s) => s.citation?.chunk_id === citation?.chunk_id && citation !== undefined);
  if (!citation) return <sup className="text-muted-foreground">[{number}]</sup>;
  const label = pageLabel(citation);
  return (
    <Tooltip
      content={
        <span className="block max-w-xs">
          <span className="block font-medium">
            {citation.document_title}
            {label ? ` · ${label}` : ""}
          </span>
          <span className="line-clamp-3 opacity-80">{citation.snippet}</span>
        </span>
      }
    >
      <button
        type="button"
        onClick={() => open(citation)}
        aria-label={`Source ${number}: ${citation.document_title}${label ? `, ${label}` : ""}`}
        className={cn(
          "mx-0.5 inline-flex h-4.5 min-w-4.5 -translate-y-px items-center justify-center rounded px-1 align-middle text-[0.7rem] leading-none font-semibold transition-colors",
          active ? "bg-primary text-primary-foreground" : "bg-primary/15 text-primary hover:bg-primary/25",
        )}
      >
        {number}
      </button>
    </Tooltip>
  );
}

function AnswerMarkdownImpl({ content, citations }: { content: string; citations: Citation[] }) {
  const components: Components = {
    a({ href, children, ...props }) {
      const n = citationIndex(href);
      if (n !== null) return <CitationChip number={n} citation={citations.find((c) => c.index === n)} />;
      return (
        <a href={href} target="_blank" rel="noreferrer noopener" {...props}>
          {children}
        </a>
      );
    },
  };
  return (
    <div className="prose-answer">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {linkCitations(content)}
      </ReactMarkdown>
    </div>
  );
}

export const AnswerMarkdown = memo(AnswerMarkdownImpl);
