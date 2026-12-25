type Formatter = (value: number, name: string) => string;

/** The parts of a Recharts tooltip payload entry this tooltip reads. */
interface TooltipEntry {
  dataKey?: unknown;
  name?: unknown;
  value?: unknown;
  color?: string;
}

/** Tooltip in the app's own card style; values use text colors, swatches carry identity. */
export function ChartTooltip({
  active,
  payload,
  label,
  format = (v) => String(v),
  labelFormat = (l) => l,
}: {
  active?: boolean;
  payload?: readonly TooltipEntry[];
  label?: unknown;
  format?: Formatter;
  labelFormat?: (label: string) => string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="min-w-36 rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <p className="mb-1 font-medium">{labelFormat(String(label ?? ""))}</p>
      <ul className="space-y-0.5">
        {payload.map((entry) => (
          <li
            key={String(entry.dataKey ?? entry.name)}
            className="flex items-center gap-2"
          >
            <span
              className="size-2 shrink-0 rounded-sm"
              style={{ background: entry.color }}
              aria-hidden
            />
            <span className="flex-1 text-muted-foreground">
              {String(entry.name ?? "")}
            </span>
            <span className="font-medium tabular-nums">
              {typeof entry.value === "number"
                ? format(entry.value, String(entry.name))
                : "–"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
