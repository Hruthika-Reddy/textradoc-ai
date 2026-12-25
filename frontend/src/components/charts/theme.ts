/** Categorical slots in fixed order: a run keeps its color, whatever else is shown. */
export const SERIES = [
  "var(--series-1)",
  "var(--series-2)",
  "var(--series-3)",
  "var(--series-4)",
  "var(--series-5)",
  "var(--series-6)",
] as const;

/** Color of the i-th series. Callers cap series at six (more fold into a table), so this never cycles. */
export function seriesColor(index: number): string {
  return SERIES[index] ?? SERIES[5];
}

/** Reserved for states (answered / not found / error); always shown with a label. */
export const STATUS = {
  good: "var(--status-good)",
  warning: "var(--status-warning)",
  critical: "var(--status-critical)",
};

export interface LegendItem {
  label: string;
  color: string;
}

/** Recessive axes: muted ticks, no axis line, no tick marks. */
export const AXIS = {
  tick: { fill: "var(--muted-foreground)", fontSize: 12 },
  axisLine: false,
  tickLine: false,
} as const;

export const GRID = { stroke: "var(--border)", vertical: false } as const;

/** Rounded data end for vertical bars (anchored at the baseline). */
export const BAR_RADIUS: [number, number, number, number] = [4, 4, 0, 0];

/** Hover band behind the hovered category. */
export const CURSOR = { fill: "var(--muted)", opacity: 0.6 };
