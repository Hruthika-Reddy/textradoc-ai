import type { BBox, Citation } from "@/types/api";

/** Prefix used for in-answer citation links: [2] becomes [2](#cite-2). */
export const CITE_PREFIX = "#cite-";

/**
 * Turn citation markers like "[1]" or "[1, 3]" into markdown links so the
 * renderer can replace them with clickable chips. Code spans/blocks, existing
 * links ("[text](url)") and reference definitions are left untouched.
 */
export function linkCitations(markdown: string): string {
  // Split out fenced blocks and inline code; only transform the prose parts.
  const parts = markdown.split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/g);
  return parts
    .map((part, i) => {
      if (i % 2 === 1) return part;
      return part.replace(/\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\](?![(:])/g, (_, list: string) =>
        list
          .split(",")
          .map((n) => `[${n.trim()}](${CITE_PREFIX}${n.trim()})`)
          .join(""),
      );
    })
    .join("");
}

/** The citation number in a "#cite-N" href, or null. */
export function citationIndex(href: string | undefined): number | null {
  if (!href?.startsWith(CITE_PREFIX)) return null;
  const n = Number(href.slice(CITE_PREFIX.length));
  return Number.isInteger(n) ? n : null;
}

export interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * Convert a bbox in PDF points (top-left origin, as stored by ingestion) into
 * CSS pixels on a page rendered at ``renderedWidth`` px wide.
 */
export function bboxToRect(box: BBox, pageWidthPoints: number, renderedWidth: number): Rect {
  const scale = renderedWidth / pageWidthPoints;
  const pad = 2;
  return {
    left: box.x0 * scale - pad,
    top: box.y0 * scale - pad,
    width: (box.x1 - box.x0) * scale + pad * 2,
    height: (box.y1 - box.y0) * scale + pad * 2,
  };
}

/** Page the viewer should open first for a citation. */
export function firstPage(citation: Citation): number {
  return citation.bboxes[0]?.page ?? citation.page ?? 1;
}

/** Human label like "p. 4" or "pp. 4–5". */
export function pageLabel(citation: Citation): string | null {
  if (citation.page == null) return null;
  if (citation.page_end && citation.page_end !== citation.page) return `pp. ${citation.page}–${citation.page_end}`;
  return `p. ${citation.page}`;
}
