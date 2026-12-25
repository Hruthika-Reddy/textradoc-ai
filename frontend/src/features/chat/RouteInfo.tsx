import { CalculatorIcon, ColumnsIcon, ListTreeIcon, ScrollTextIcon, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/tooltip";
import type { Route } from "@/types/api";

const ROUTES: Record<Exclude<Route, "rag">, { label: string; hint: string; icon: LucideIcon }> = {
  summary: { label: "Summary", hint: "Summarised every section of the document(s).", icon: ScrollTextIcon },
  compare: { label: "Comparison", hint: "Searched each document separately, then compared them.", icon: ColumnsIcon },
  table: { label: "Table calculation", hint: "Computed exactly over table data from your documents.", icon: CalculatorIcon },
  multi_hop: { label: "Multi-step", hint: "Split into sub-questions, answered each, then combined.", icon: ListTreeIcon },
};

export function RouteBadge({ route }: { route: Route | null }) {
  if (!route || route === "rag") return null;
  const { label, hint, icon: Icon } = ROUTES[route];
  return (
    <Tooltip content={hint}>
      <Badge variant="secondary">
        <Icon /> {label}
      </Badge>
    </Tooltip>
  );
}

const asStrings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];

/** "How this was answered": sub-questions, documents compared, the table query. */
export function RouteDetails({ route, details }: { route: Route | null; details: Record<string, unknown> }) {
  if (!route || route === "rag") return null;
  const subs = asStrings(details.sub_questions);
  const docs = asStrings(details.documents);
  const query = details.table_query;
  if (!subs.length && !docs.length && !query) return null;
  return (
    <details className="rounded-lg border bg-muted/30 px-3 py-2 text-xs">
      <summary className="cursor-pointer font-medium text-muted-foreground">How this was answered</summary>
      <div className="mt-2 space-y-2">
        {subs.length > 0 && (
          <ol className="list-decimal space-y-0.5 pl-5">
            {subs.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ol>
        )}
        {docs.length > 0 && (
          <p>
            <span className="text-muted-foreground">Documents: </span>
            {docs.join(" · ")}
            {typeof details.strategy === "string" && details.strategy === "map_reduce" && (
              <span className="text-muted-foreground"> (summarised in {String(details.parts)} parts)</span>
            )}
          </p>
        )}
        {query != null && (
          <>
            {typeof details.table_document === "string" && (
              <p>
                <span className="text-muted-foreground">Table from: </span>
                {details.table_document}
              </p>
            )}
            <pre className="overflow-x-auto rounded bg-muted p-2 font-mono text-[11px]">{JSON.stringify(query, null, 2)}</pre>
          </>
        )}
        {typeof details.fallback_from === "string" && (
          <p className="text-muted-foreground">
            The {details.fallback_from.replace("_", "-")} route found nothing to work with, so this is a standard answer.
          </p>
        )}
      </div>
    </details>
  );
}
