import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheckIcon, Loader2Icon, PlayIcon, RotateCcwIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { documentApi, studyApi } from "@/api/endpoints";
import { EmptyState } from "@/components/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label, Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { documentsKey } from "@/hooks/useDocumentEvents";
import { useCurrentWorkspace } from "@/hooks/useWorkspace";
import { cn, formatRelative } from "@/lib/utils";
import type { Difficulty, PracticeTestCreate } from "@/types/api";

import { progressKey, scoreTone, testsKey } from "./shared";
import { TakeTest } from "./TakeTest";

const MAX_DOCUMENTS = 5;
const DIFFICULTIES: { value: Difficulty; label: string }[] = [
  { value: "mixed", label: "Mixed (recommended)" },
  { value: "easy", label: "Easy: facts and definitions" },
  { value: "medium", label: "Medium: understanding" },
  { value: "hard", label: "Hard: apply and reason" },
];
const TIMERS = [0, 5, 10, 15, 20, 30, 45, 60];

export default function PracticePage() {
  const { testId } = useParams();
  const { workspaceId } = useCurrentWorkspace();
  if (testId) return <TakeTest key={testId} workspaceId={workspaceId} testId={testId} />;
  return <PracticeHome workspaceId={workspaceId} />;
}

function PracticeHome({ workspaceId }: { workspaceId: string }) {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [chosen, setChosen] = useState<string[]>(() =>
    (params.get("docs") ?? "").split(",").filter(Boolean).slice(0, MAX_DOCUMENTS),
  );
  const [count, setCount] = useState<PracticeTestCreate["question_count"]>(10);
  const [difficulty, setDifficulty] = useState<Difficulty>("mixed");
  const [minutes, setMinutes] = useState(10);

  const docs = useQuery({
    queryKey: [...documentsKey(workspaceId), { status: "ready", limit: 100 }],
    queryFn: () => documentApi.list(workspaceId, { status: "ready", limit: 100 }),
  });
  const tests = useQuery({ queryKey: testsKey(workspaceId), queryFn: () => studyApi.tests(workspaceId) });

  const create = useMutation({
    mutationFn: () =>
      studyApi.createTest(workspaceId, {
        document_ids: chosen,
        question_count: count,
        difficulty,
        time_limit_minutes: minutes || null,
      }),
    onSuccess: (test) => {
      void client.invalidateQueries({ queryKey: testsKey(workspaceId) });
      navigate(`/w/${workspaceId}/practice/${test.id}`);
    },
    onError: (error) => toast.error(errorMessage(error)),
  });
  const remove = useMutation({
    mutationFn: (id: string) => studyApi.deleteTest(workspaceId, id),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: testsKey(workspaceId) });
      void client.invalidateQueries({ queryKey: progressKey(workspaceId) });
      toast.success("Test deleted.");
    },
    onError: (error) => toast.error(errorMessage(error)),
  });

  if (docs.isLoading) {
    return (
      <div className="mx-auto max-w-4xl space-y-4 p-6">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  const readyDocs = docs.data?.items ?? [];
  if (!readyDocs.length) {
    return (
      <EmptyState
        icon={ClipboardCheckIcon}
        title="Upload documents first"
        description="Upload documents. Then you can make practice tests from them."
        action={
          <Button asChild>
            <Link to={`/w/${workspaceId}/documents`}>Go to documents</Link>
          </Button>
        }
      />
    );
  }

  const available = chosen.filter((id) => readyDocs.some((d) => d.id === id));
  const toggle = (id: string) => {
    if (available.includes(id)) setChosen(available.filter((d) => d !== id));
    else if (available.length >= MAX_DOCUMENTS) toast.error(`Choose at most ${MAX_DOCUMENTS} documents.`);
    else setChosen([...available, id]);
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Practice tests</h1>
        <p className="text-sm text-muted-foreground">
          Pick documents, take a timed test, and see your score and the topics to review.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">New practice test</CardTitle>
          <CardDescription>Questions are written by the AI from the documents you choose.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <fieldset className="space-y-2">
            <legend className="mb-1 text-sm font-medium">
              1. Choose documents <span className="font-normal text-muted-foreground">(up to {MAX_DOCUMENTS})</span>
            </legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {readyDocs.map((doc) => {
                const on = available.includes(doc.id);
                return (
                  <label
                    key={doc.id}
                    className={cn(
                      "flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm transition-colors",
                      on ? "border-primary bg-primary/5" : "hover:bg-muted/50",
                    )}
                  >
                    <input type="checkbox" className="accent-primary" checked={on} onChange={() => toggle(doc.id)} />
                    <span className="truncate">{doc.title}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="count">2. Questions</Label>
              <Select
                id="count"
                value={count}
                onChange={(e) => setCount(Number(e.target.value) as PracticeTestCreate["question_count"])}
              >
                {[5, 10, 15, 20].map((n) => (
                  <option key={n} value={n}>
                    {n} questions
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="difficulty">3. Difficulty</Label>
              <Select id="difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value as Difficulty)}>
                {DIFFICULTIES.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="timer">4. Timer</Label>
              <Select id="timer" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
                {TIMERS.map((m) => (
                  <option key={m} value={m}>
                    {m ? `${m} minutes` : "No timer"}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button size="lg" disabled={!available.length || create.isPending} onClick={() => create.mutate()}>
              {create.isPending ? <Loader2Icon className="animate-spin" /> : <ClipboardCheckIcon />}
              {create.isPending ? "Writing your test…" : "Create test"}
            </Button>
            <p className="text-xs text-muted-foreground" aria-live="polite">
              {create.isPending
                ? "This takes about 20–40 seconds."
                : available.length
                  ? `${available.length} document${available.length > 1 ? "s" : ""} chosen`
                  : "Choose at least one document."}
            </p>
          </div>
        </CardContent>
      </Card>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Your tests</h2>
        {tests.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : !tests.data?.length ? (
          <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
            No tests yet. Your tests and scores will appear here.
          </p>
        ) : (
          <ul className="divide-y rounded-xl border">
            {tests.data.map((t) => (
              <li key={t.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{t.title}</p>
                  <p className="text-xs text-muted-foreground">
                    {t.difficulty} · {t.time_limit_minutes ? `${t.time_limit_minutes} min` : "no timer"} ·{" "}
                    {formatRelative(t.created_at)} · {t.attempts ? `taken ${t.attempts}×` : "not taken yet"}
                  </p>
                </div>
                {t.best_percent != null && (
                  <Badge variant="secondary" className={scoreTone(t.best_percent)}>
                    Best {t.best_percent}%
                  </Badge>
                )}
                <Button size="sm" variant={t.attempts ? "outline" : "default"} asChild>
                  <Link to={`/w/${workspaceId}/practice/${t.id}`}>
                    {t.attempts ? <RotateCcwIcon /> : <PlayIcon />} {t.attempts ? "Retake" : "Start"}
                  </Link>
                </Button>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Delete ${t.title}`}
                  disabled={remove.isPending}
                  onClick={() => {
                    if (window.confirm("Delete this test and its scores?")) remove.mutate(t.id);
                  }}
                >
                  <Trash2Icon />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
