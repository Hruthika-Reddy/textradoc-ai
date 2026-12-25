import { BarChart3Icon, TableIcon } from "lucide-react";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

import { type LegendItem } from "./theme";

export function Legend({ items }: { items: LegendItem[] }) {
  return (
    <ul
      className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground"
      aria-label="Legend"
    >
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <span
            className="size-2.5 shrink-0 rounded-sm"
            style={{ background: item.color }}
            aria-hidden
          />
          <span className="text-foreground">{item.label}</span>
        </li>
      ))}
    </ul>
  );
}

export interface TableView {
  columns: string[];
  rows: (string | number)[][];
}

/**
 * Card around one chart: title, legend (for two or more series) and a table view of
 * the same numbers, so nothing depends on telling colors apart.
 */
export function ChartFrame({
  title,
  description,
  legend,
  table,
  height = 240,
  children,
}: {
  title: string;
  description?: ReactNode;
  legend?: LegendItem[];
  table: TableView;
  height?: number;
  children: ReactNode;
}) {
  const [showTable, setShowTable] = useState(false);
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-2 space-y-0">
        <div className="space-y-1">
          <CardTitle className="text-base">{title}</CardTitle>
          {description && <CardDescription>{description}</CardDescription>}
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-pressed={showTable}
          aria-label={
            showTable ? `Show ${title} as a chart` : `Show ${title} as a table`
          }
          onClick={() => setShowTable((v) => !v)}
        >
          {showTable ? <BarChart3Icon /> : <TableIcon />}
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {legend && legend.length > 1 && <Legend items={legend} />}
        {showTable ? (
          <div className="max-h-80 overflow-auto rounded-md border">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-muted text-left text-xs text-muted-foreground">
                <tr>
                  {table.columns.map((c) => (
                    <th key={c} className="px-3 py-2 font-medium">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y tabular-nums">
                {table.rows.map((row, i) => (
                  <tr key={i}>
                    {row.map((cell, j) => (
                      <td key={j} className="px-3 py-1.5">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div style={{ height }}>{children}</div>
        )}
      </CardContent>
    </Card>
  );
}
