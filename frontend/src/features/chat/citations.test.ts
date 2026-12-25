import type { Citation } from "@/types/api";

import { bboxToRect, citationIndex, firstPage, linkCitations, pageLabel } from "./citations";
import { findSnippet } from "./textMatch";

describe("linkCitations", () => {
  it("links single and grouped markers", () => {
    expect(linkCitations("Leave is 20 days [1]. Also [2, 3].")).toBe(
      "Leave is 20 days [1](#cite-1). Also [2](#cite-2)[3](#cite-3).",
    );
  });

  it("leaves code and real links alone", () => {
    const text = "See `arr[0]` and [docs](https://x.y) and\n```\nx[1]\n```\nthen [4]";
    expect(linkCitations(text)).toBe("See `arr[0]` and [docs](https://x.y) and\n```\nx[1]\n```\nthen [4](#cite-4)");
  });

  it("reads the index back", () => {
    expect(citationIndex("#cite-12")).toBe(12);
    expect(citationIndex("https://example.com")).toBeNull();
  });
});

describe("bboxToRect", () => {
  it("scales PDF points to rendered pixels", () => {
    const rect = bboxToRect({ page: 1, x0: 100, y0: 200, x1: 300, y1: 220 }, 612, 306);
    expect(rect).toEqual({ left: 48, top: 98, width: 104, height: 14 });
  });
});

describe("citation labels", () => {
  const base = { page: 4, page_end: 5, bboxes: [] } as unknown as Citation;
  it("formats page ranges and picks the first page", () => {
    expect(pageLabel(base)).toBe("pp. 4–5");
    expect(pageLabel({ ...base, page_end: 4 })).toBe("p. 4");
    expect(firstPage({ ...base, bboxes: [{ page: 7, x0: 0, y0: 0, x1: 1, y1: 1 }] })).toBe(7);
    expect(firstPage(base)).toBe(4);
  });
});

describe("findSnippet", () => {
  it("matches across different whitespace", () => {
    const text = "Intro.\n\nEmployees receive   twenty days\nof paid leave each year. End.";
    const range = findSnippet(text, "Employees receive twenty days of paid leave each year.");
    expect(range).not.toBeNull();
    expect(text.slice(...range!)).toBe("Employees receive   twenty days\nof paid leave each year.");
  });

  it("returns null when absent", () => {
    expect(findSnippet("nothing here at all", "completely different words entirely")).toBeNull();
  });
});
