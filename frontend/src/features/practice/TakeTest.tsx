import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeftIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ClipboardCheckIcon,
  Loader2Icon,
  PlayIcon,
  SendIcon,
  TimerIcon,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { studyApi } from "@/api/endpoints";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import type { AttemptResult, PracticeTest } from "@/types/api";

import { Results } from "./Results";
import { formatClock, progressKey, testsKey } from "./shared";

type Phase = "intro" | "running" | "done";

/** One test: intro, then one question at a time (with a timer), then the marked result. */
export function TakeTest({ workspaceId, testId }: { workspaceId: string; testId: string }) {
  const [params] = useSearchParams();
  const attemptId = params.get("attempt");
  const test = useQuery({
    queryKey: ["practice-test", workspaceId, testId],
    queryFn: () => studyApi.test(workspaceId, testId),
  });
  const past = useQuery({
    queryKey: ["practice-attempt", workspaceId, testId, attemptId],
    queryFn: () => studyApi.attempt(workspaceId, testId, attemptId!),
    enabled: Boolean(attemptId),
  });
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [round, setRound] = useState(0);

  const back = (
    <Button variant="ghost" size="sm" asChild>
      <Link to={`/w/${workspaceId}/practice`}>
        <ArrowLeftIcon /> All tests
      </Link>
    </Button>
  );

  if (test.isLoading || (attemptId && past.isLoading)) {
    return (
      <div className="mx-auto max-w-3xl space-y-4 p-6">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }
  if (test.isError || !test.data) {
    return (
      <div className="mx-auto max-w-3xl space-y-4 p-6">
        {back}
        <p className="text-sm text-destructive">{errorMessage(test.error)}</p>
      </div>
    );
  }

  const shown = result ?? (round === 0 ? past.data : undefined);
  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
      {back}
      {shown ? (
        <Results
          workspaceId={workspaceId}
          result={shown}
          onRetake={() => {
            setResult(null);
            setRound((r) => r + 1);
          }}
        />
      ) : (
        <Sitting key={round} workspaceId={workspaceId} test={test.data} onDone={setResult} />
      )}
    </div>
  );
}

function Sitting({
  workspaceId,
  test,
  onDone,
}: {
  workspaceId: string;
  test: PracticeTest;
  onDone: (result: AttemptResult) => void;
}) {
  const client = useQueryClient();
  const total = test.questions.length;
  const [phase, setPhase] = useState<Phase>("intro");
  const [current, setCurrent] = useState(0);
  const [answers, setAnswers] = useState<(number | null)[]>(() => Array<number | null>(total).fill(null));
  const [startedAt, setStartedAt] = useState(0);
  const [now, setNow] = useState(0);
  const submitted = useRef(false);

  const limit = test.time_limit_minutes ? test.time_limit_minutes * 60 : null;
  const elapsed = phase === "running" ? Math.floor((now - startedAt) / 1000) : 0;
  const remaining = limit != null ? limit - elapsed : null;

  const submit = useMutation({
    mutationFn: (seconds: number) => studyApi.submit(workspaceId, test.id, answers, seconds),
    onSuccess: (result) => {
      setPhase("done");
      void client.invalidateQueries({ queryKey: testsKey(workspaceId) });
      void client.invalidateQueries({ queryKey: progressKey(workspaceId) });
      onDone(result);
    },
    onError: (error) => {
      submitted.current = false;
      toast.error(errorMessage(error));
    },
  });
  const finish = useCallback(
    (seconds: number) => {
      if (submitted.current) return;
      submitted.current = true;
      submit.mutate(seconds);
    },
    [submit],
  );

  // Tick once a second while the test runs.
  useEffect(() => {
    if (phase !== "running") return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [phase]);

  // Time is up: hand in what is answered.
  useEffect(() => {
    if (remaining != null && remaining <= 0 && phase === "running") {
      toast.info("Time is up! Your answers were submitted.");
      finish(limit ?? 0);
    }
  }, [remaining, phase, finish, limit]);

  const answered = answers.filter((a) => a != null).length;

  if (phase === "intro") {
    return (
      <Card>
        <CardContent className="space-y-5 py-8 text-center">
          <div className="mx-auto w-fit rounded-full bg-primary/10 p-3 text-primary">
            <ClipboardCheckIcon className="size-7" />
          </div>
          <div className="space-y-1">
            <h1 className="text-xl font-semibold break-words">{test.title}</h1>
            <p className="text-sm text-muted-foreground">
              {total} questions · {test.difficulty} ·{" "}
              {test.time_limit_minutes ? `${test.time_limit_minutes} minute timer` : "no timer"}
            </p>
          </div>
          <ul className="mx-auto max-w-sm space-y-1 text-left text-sm text-muted-foreground">
            <li>• Choose one answer per question. You can go back and change answers.</li>
            {test.time_limit_minutes && <li>• When the timer ends, your answers are submitted automatically.</li>}
            <li>• At the end you see the right answers, explanations and topics to review.</li>
          </ul>
          <Button
            size="lg"
            onClick={() => {
              const t = Date.now();
              setStartedAt(t);
              setNow(t);
              setPhase("running");
            }}
          >
            <PlayIcon /> Start test
          </Button>
        </CardContent>
      </Card>
    );
  }

  const question = test.questions[current]!;
  const last = current === total - 1;
  const handIn = () => {
    const missing = total - answered;
    if (missing > 0 && !window.confirm(`${missing} question${missing > 1 ? "s are" : " is"} not answered. Submit anyway?`)) return;
    finish(elapsed);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium">
          Question {current + 1} of {total}
        </p>
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">{answered} answered</span>
          {remaining != null && (
            <Badge
              variant="secondary"
              className={cn("gap-1 font-mono text-sm tabular-nums", remaining <= 60 && "bg-destructive/10 text-destructive")}
              aria-live={remaining <= 60 ? "polite" : "off"}
            >
              <TimerIcon className="size-3.5" /> {formatClock(remaining)}
            </Badge>
          )}
        </div>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div className="h-full bg-primary transition-all" style={{ width: `${((current + 1) / total) * 100}%` }} />
      </div>

      <Card>
        <CardContent className="space-y-4 py-6">
          <fieldset className="space-y-3">
            <legend className="text-base leading-relaxed font-medium">{question.question}</legend>
            {question.options.map((option, j) => {
              const chosen = answers[current] === j;
              return (
                <label
                  key={`${current}-${j}`}
                  className={cn(
                    "flex cursor-pointer items-center gap-3 rounded-lg border px-4 py-3 text-sm transition-colors",
                    chosen ? "border-primary bg-primary/5" : "hover:bg-muted/50",
                  )}
                >
                  <input
                    type="radio"
                    name={`q-${current}`}
                    className="accent-primary"
                    checked={chosen}
                    onChange={() => setAnswers((a) => a.map((v, i) => (i === current ? j : v)))}
                  />
                  <span className="font-semibold text-muted-foreground">{String.fromCharCode(65 + j)}.</span>
                  <span>{option}</span>
                </label>
              );
            })}
          </fieldset>
          {question.topic && <p className="text-xs text-muted-foreground">Topic: {question.topic}</p>}
        </CardContent>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="outline" disabled={current === 0} onClick={() => setCurrent((c) => c - 1)}>
          <ChevronLeftIcon /> Previous
        </Button>
        {last ? (
          <Button onClick={handIn} disabled={submit.isPending}>
            {submit.isPending ? <Loader2Icon className="animate-spin" /> : <SendIcon />} Submit test
          </Button>
        ) : (
          <Button onClick={() => setCurrent((c) => c + 1)}>
            Next <ChevronRightIcon />
          </Button>
        )}
      </div>

      <nav aria-label="Jump to question" className="flex flex-wrap gap-1.5">
        {test.questions.map((_, i) => (
          <button
            key={i}
            type="button"
            aria-label={`Question ${i + 1}${answers[i] != null ? ", answered" : ""}`}
            aria-current={i === current ? "step" : undefined}
            onClick={() => setCurrent(i)}
            className={cn(
              "size-8 rounded-md border text-xs font-medium tabular-nums transition-colors",
              answers[i] != null && "border-primary/40 bg-primary/10",
              i === current && "ring-2 ring-primary",
            )}
          >
            {i + 1}
          </button>
        ))}
        {!last && (
          <Button variant="ghost" size="sm" className="ml-auto" onClick={handIn} disabled={submit.isPending}>
            Submit now
          </Button>
        )}
      </nav>
    </div>
  );
}
