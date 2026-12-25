/** Query keys and small formatting helpers shared by the practice and progress pages. */

export const testsKey = (ws: string) => ["practice-tests", ws] as const;
export const progressKey = (ws: string) => ["progress", ws] as const;

/** Text color for a score: good from 80%, fair from 60%, otherwise needs work. */
export function scoreTone(percent: number): string {
  if (percent >= 80) return "text-success";
  if (percent >= 60) return "text-amber-700 dark:text-amber-400";
  return "text-destructive";
}

export function scoreLabel(percent: number): string {
  if (percent >= 90) return "Excellent!";
  if (percent >= 80) return "Great work!";
  if (percent >= 60) return "Good effort, almost there.";
  if (percent >= 40) return "Keep practising.";
  return "Time to review these topics.";
}

/** "4:05" for 245 seconds. */
export function formatClock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
