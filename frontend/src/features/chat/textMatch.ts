/**
 * Locate a citation snippet inside a document's full text. Whitespace is
 * normalised on both sides; if the whole snippet is not found, its first
 * words are tried. Returns [start, end) offsets in the original text, or null.
 */
export function findSnippet(text: string, snippet: string): [number, number] | null {
  const words = snippet.replace(/…$/, "").trim().split(/\s+/).filter(Boolean);
  for (const count of [words.length, 12, 6]) {
    if (count > words.length || count < 3) continue;
    const pattern = words
      .slice(0, count)
      .map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .join("\\s+");
    const match = new RegExp(pattern, "i").exec(text);
    if (match) {
      // Extend a partial match to roughly the snippet's length.
      const end = count === words.length ? match.index + match[0].length : Math.min(text.length, match.index + snippet.length);
      return [match.index, end];
    }
  }
  return null;
}
