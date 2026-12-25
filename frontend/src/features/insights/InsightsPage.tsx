import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Loader2Icon,
  MessageSquareIcon,
  RefreshCwIcon,
  SparklesIcon,
} from "lucide-react";
import { Link, Navigate, NavLink, useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { documentApi, insightApi } from "@/api/endpoints";
import { EmptyState } from "@/components/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { documentsKey } from "@/hooks/useDocumentEvents";
import { useCurrentWorkspace } from "@/hooks/useWorkspace";
import { cn, formatRelative } from "@/lib/utils";
import type { InsightContentMap, InsightKind, InsightList, StudyKind } from "@/types/api";

import { pickInsight } from "./pick";
import { findSection, STUDY_SECTIONS } from "./sections";
import { Flashcards, GlossaryView, MindMapView, QuizView } from "./StudyViews";

const insightsKey = (ws: string, doc: string) => ["insights", ws, doc] as const;

export default function InsightsPage() {
  const { workspaceId } = useCurrentWorkspace();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { section: slug } = useParams();
  const section = findSection(slug);
  const tool: StudyKind = section?.kind ?? "flashcards";

  const docs = useQuery({
    queryKey: [...documentsKey(workspaceId), { status: "ready", limit: 100 }],
    queryFn: () => documentApi.list(workspaceId, { status: "ready", limit: 100 }),
  });
  const readyDocs = docs.data?.items ?? [];
  const documentId = params.get("doc") ?? readyDocs[0]?.id ?? "";
  const document = readyDocs.find((d) => d.id === documentId);

  const insights = useQuery({
    queryKey: insightsKey(workspaceId, documentId),
    queryFn: () => insightApi.list(workspaceId, documentId),
    enabled: Boolean(documentId),
    // The overview is written by a background job right after ingestion.
    refetchInterval: (q) => (q.state.data?.generating ? 4000 : false),
  });

  const generate = useMutation({
    mutationFn: (kind: InsightKind) => insightApi.generate(workspaceId, documentId, kind),
    onSuccess: (data) => client.setQueryData<InsightList>(insightsKey(workspaceId, documentId), data),
    onError: (error) => toast.error(errorMessage(error)),
  });
  const busy = (kind: InsightKind) => generate.isPending && generate.variables === kind;

  if (!section) {
    return <Navigate to={{ pathname: `/w/${workspaceId}/insights/overview`, search: params.toString() }} replace />;
  }
  if (docs.isLoading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4 p-6">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }
  if (!readyDocs.length) {
    return (
      <EmptyState
        icon={SparklesIcon}
        title="No documents ready yet"
        description="Upload a document; its summary, topics, flashcards and more appear here once it is processed."
        action={
          <Button asChild>
            <Link to={`/w/${workspaceId}/documents`}>Go to documents</Link>
          </Button>
        }
      />
    );
  }

  const items = insights.data?.items ?? [];
  const summary = pickInsight(items, "summary");
  const topics = pickInsight(items, "topics");
  const entities = pickInsight(items, "entities");
  const questions = pickInsight(items, "suggested_questions");
  const study = pickInsight(items, tool);
  const entityGroups = Object.entries(
    (entities?.content.entities ?? []).reduce<Record<string, string[]>>((groups, e) => {
      (groups[e.type] ??= []).push(e.name);
      return groups;
    }, {}),
  );

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Insights</p>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <section.icon className="size-6 text-primary" /> {section.label}
          </h1>
          <p className="text-sm text-muted-foreground">{section.description}</p>
        </div>
        <div className="flex flex-wrap gap-3">
          <div className="space-y-1">
            <Label htmlFor="insight-doc">Document</Label>
            <Select
              id="insight-doc"
              className="w-64"
              value={documentId}
              onChange={(e) => setParams({ doc: e.target.value }, { replace: true })}
            >
              {readyDocs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </Select>
          </div>
        </div>
      </div>

      <nav aria-label="Insights" className="-mx-1 flex gap-1 overflow-x-auto overflow-y-hidden border-b px-1">
        {STUDY_SECTIONS.map((s) => (
          <NavLink
            key={s.slug}
            to={{ pathname: `/w/${workspaceId}/insights/${s.slug}`, search: params.toString() }}
            className={({ isActive }) =>
              cn(
                "-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "border-primary text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )
            }
          >
            <s.icon className="size-4" /> {s.label}
          </NavLink>
        ))}
      </nav>

      {insights.isError && <p className="text-sm text-destructive">{errorMessage(insights.error)}</p>}

      {section.kind === null && (
      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div>
            <CardTitle>Overview</CardTitle>
            <CardDescription>
              {summary ? `Generated ${formatRelative(summary.updated_at)}` : "Created automatically after upload."}
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" asChild>
              <Link to={`/w/${workspaceId}/chat?new=1&doc=${documentId}`}>
                <MessageSquareIcon /> Ask
              </Link>
            </Button>
            {!insights.data?.generating && (
              <Button variant="outline" size="sm" disabled={generate.isPending} onClick={() => generate.mutate("summary")}>
                {busy("summary") ? <Loader2Icon className="animate-spin" /> : <RefreshCwIcon />}
                {summary ? "Regenerate" : "Generate"}
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          {insights.isLoading || (insights.data?.generating && !summary) || busy("summary") ? (
            <div className="space-y-2" aria-busy="true">
              <p className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2Icon className="size-4 animate-spin" /> Reading {document?.title ?? "the document"}…
              </p>
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-5/6" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ) : !summary ? (
            <p className="text-sm text-muted-foreground">
              No overview yet. Generate one to get a summary, topics, names and suggested questions.
            </p>
          ) : (
            <>
              <p className="text-sm leading-relaxed whitespace-pre-line">{summary.content.summary}</p>

              {topics && topics.content.topics.length > 0 && (
                <section>
                  <h3 className="mb-2 text-sm font-medium">Key topics</h3>
                  <ul className="grid gap-2 sm:grid-cols-2">
                    {topics.content.topics.map((t) => (
                      <li key={t.name} className="rounded-lg border p-3 text-sm">
                        <p className="font-medium">{t.name}</p>
                        {t.description && <p className="text-muted-foreground">{t.description}</p>}
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {entityGroups.length > 0 && (
                <section>
                  <h3 className="mb-2 text-sm font-medium">Names and entities</h3>
                  <div className="space-y-1.5">
                    {entityGroups.map(([type, names]) => (
                      <div key={type} className="flex flex-wrap items-center gap-1.5">
                        <span className="w-24 text-xs text-muted-foreground capitalize">{type}</span>
                        {names.map((n) => (
                          <Badge key={n} variant="outline">
                            {n}
                          </Badge>
                        ))}
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {questions && questions.content.questions.length > 0 && (
                <section>
                  <h3 className="mb-2 text-sm font-medium">Suggested questions</h3>
                  <div className="flex flex-wrap gap-2">
                    {questions.content.questions.map((q) => (
                      <Button
                        key={q}
                        variant="outline"
                        size="sm"
                        className="h-auto py-1.5 text-left whitespace-normal"
                        onClick={() =>
                          navigate(
                            `/w/${workspaceId}/chat?new=1&doc=${documentId}&q=${encodeURIComponent(q)}`,
                          )
                        }
                      >
                        {q}
                      </Button>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </CardContent>
      </Card>

      )}

      {section.kind !== null && (
      <Card>
        <CardContent className="space-y-4 pt-6">
          <div>
            {busy(tool) ? (
              <p className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2Icon className="size-4 animate-spin" /> Creating {section.label.toLowerCase()}… this can take up to a minute.
              </p>
            ) : study ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>Generated {formatRelative(study.updated_at)}</span>
                  <Button variant="ghost" size="sm" disabled={generate.isPending} onClick={() => generate.mutate(tool)}>
                    <RefreshCwIcon /> Regenerate
                  </Button>
                </div>
                {tool === "flashcards" && <Flashcards key={study.id + study.updated_at} content={study.content as InsightContentMap["flashcards"]} workspaceId={workspaceId} documentId={documentId} />}
                {tool === "quiz" && <QuizView key={study.id + study.updated_at} content={study.content as InsightContentMap["quiz"]} />}
                {tool === "glossary" && <GlossaryView content={study.content as InsightContentMap["glossary"]} />}
                {tool === "mind_map" && <MindMapView content={study.content as InsightContentMap["mind_map"]} />}
              </div>
            ) : (
              <div className="flex flex-col items-start gap-3">
                <p className="text-sm text-muted-foreground">{section.hint}</p>
                <Button disabled={generate.isPending || !documentId} onClick={() => generate.mutate(tool)}>
                  <SparklesIcon /> Generate {section.label.toLowerCase()}
                </Button>
              </div>
            )}
          </div>
        </CardContent>
      </Card>
      )}
    </div>
  );
}
