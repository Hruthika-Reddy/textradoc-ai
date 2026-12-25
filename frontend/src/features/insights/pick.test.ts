import { describe, expect, it } from "vitest";

import type { Insight } from "@/types/api";

import { pickInsight } from "./pick";
import { toOutline } from "./outline";

const insight = (kind: Insight["kind"], updated_at: string): Insight => ({
  id: `${kind}-${updated_at}`,
  document_id: "d",
  kind,
  language: "en",
  content: {},
  model: null,
  updated_at,
});

describe("pickInsight", () => {
  const items = [insight("quiz", "2026-12-09T00:00:00Z"), insight("quiz", "2026-12-24T00:00:00Z")];

  it("returns the newest of a kind", () => {
    expect(pickInsight(items, "quiz")?.id).toBe("quiz-2026-12-24T00:00:00Z");
  });

  it("returns nothing for a kind that was not generated", () => {
    expect(pickInsight(items, "glossary")).toBeUndefined();
  });
});

describe("toOutline", () => {
  it("indents children", () => {
    const root = { title: "Policy", children: [{ title: "Leave", children: [{ title: "20 days", children: [] }] }] };
    expect(toOutline(root)).toBe("- Policy\n  - Leave\n    - 20 days");
  });
});
