import type { Insight, InsightContentMap, InsightKind } from "@/types/api";

/** The most recently written insight of ``kind``. */
export function pickInsight<K extends InsightKind>(
  items: Insight[],
  kind: K,
): (Insight & { content: InsightContentMap[K] }) | undefined {
  const [latest] = items.filter((i) => i.kind === kind).sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return latest as (Insight & { content: InsightContentMap[K] }) | undefined;
}
