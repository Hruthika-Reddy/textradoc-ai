export const STUDY_WINDOW = 14;

/** The last 14 days, oldest first, marking the days with any study activity. */
export function studyStrip(days: string[], today = new Date()): { date: string; label: string; active: boolean }[] {
  const active = new Set(days);
  return Array.from({ length: STUDY_WINDOW }, (_, i) => {
    const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - (STUDY_WINDOW - 1 - i)));
    const iso = d.toISOString().slice(0, 10);
    return {
      date: iso,
      label: d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }),
      active: active.has(iso),
    };
  });
}
