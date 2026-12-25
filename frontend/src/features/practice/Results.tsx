import { CheckCircle2Icon, GraduationCapIcon, PlusIcon, RotateCcwIcon, TrendingUpIcon, XCircleIcon } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { AttemptResult } from "@/types/api";

import { formatClock, scoreLabel, scoreTone } from "./shared";

/** The marked test: score, topics to review, and every question with its explanation. */
export function Results({
  workspaceId,
  result,
  onRetake,
}: {
  workspaceId: string;
  result: AttemptResult;
  onRetake: () => void;
}) {
  const [onlyWrong, setOnlyWrong] = useState(false);
  const revise = result.topics
    .filter((t) => t.correct < t.total)
    .sort((a, b) => a.correct / a.total - b.correct / b.total);
  const mastered = result.topics.filter((t) => t.correct === t.total);
  const wrong = result.questions.filter((q) => !q.is_correct).length;
  const assistantLink = (topic: string) =>
    `/w/${workspaceId}/chat?new=1&q=${encodeURIComponent(`Explain ${topic} step by step in simple words, with an example.`)}`;

  return (
    <div className="space-y-5">
      <Card>
        <CardContent className="flex flex-col items-center gap-2 py-8 text-center">
          <p className="text-sm text-muted-foreground">{result.title}</p>
          <p className={cn("text-6xl font-bold tabular-nums", scoreTone(result.percent))}>{result.percent}%</p>
          <p className="text-lg font-medium">{scoreLabel(result.percent)}</p>
          <p className="text-sm text-muted-foreground">
            {result.correct} of {result.total} correct
            {result.duration_seconds != null && ` · time ${formatClock(result.duration_seconds)}`}
          </p>
          <div className="mt-3 flex flex-wrap justify-center gap-2">
            <Button onClick={onRetake}>
              <RotateCcwIcon /> Retake test
            </Button>
            <Button variant="outline" asChild>
              <Link to={`/w/${workspaceId}/practice`}>
                <PlusIcon /> New test
              </Link>
            </Button>
            <Button variant="outline" asChild>
              <Link to={`/w/${workspaceId}/progress`}>
                <TrendingUpIcon /> My progress
              </Link>
            </Button>
          </div>
        </CardContent>
      </Card>

      {(revise.length > 0 || mastered.length > 0) && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{revise.length ? "Topics to review" : "All topics mastered"}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {revise.map((t) => (
              <div key={t.topic} className="flex flex-wrap items-center gap-3 rounded-lg border px-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{t.topic}</p>
                  <p className="text-xs text-muted-foreground">
                    {t.correct} of {t.total} correct
                  </p>
                </div>
                <Button size="sm" variant="outline" asChild>
                  <Link to={assistantLink(t.topic)}>
                    <GraduationCapIcon /> Ask the AI
                  </Link>
                </Button>
              </div>
            ))}
            {mastered.length > 0 && (
              <p className="text-sm text-muted-foreground">
                <CheckCircle2Icon className="mr-1 inline size-4 text-success" />
                Strong: {mastered.map((t) => t.topic).join(", ")}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Review answers</h2>
          {wrong > 0 && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="accent-primary" checked={onlyWrong} onChange={(e) => setOnlyWrong(e.target.checked)} />
              Only mistakes ({wrong})
            </label>
          )}
        </div>
        <ol className="space-y-3">
          {result.questions.map((q, i) =>
            onlyWrong && q.is_correct ? null : (
              <li key={i} className={cn("rounded-xl border border-l-4 p-4", q.is_correct ? "border-l-success" : "border-l-destructive")}>
                <p className="flex gap-2 font-medium">
                  {q.is_correct ? (
                    <CheckCircle2Icon className="mt-0.5 size-4 shrink-0 text-success" aria-label="Correct" />
                  ) : (
                    <XCircleIcon className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Wrong" />
                  )}
                  <span>
                    {i + 1}. {q.question}
                  </span>
                </p>
                <ul className="mt-2 space-y-1 text-sm">
                  {q.options.map((option, j) => (
                    <li
                      key={j}
                      className={cn(
                        "rounded-md px-3 py-1.5",
                        j === q.answer_index && "bg-success/10 font-medium",
                        j === q.chosen_index && j !== q.answer_index && "bg-destructive/10 line-through",
                      )}
                    >
                      {String.fromCharCode(65 + j)}. {option}
                      {j === q.answer_index && " ✓"}
                      {j === q.chosen_index && j !== q.answer_index && " (your answer)"}
                    </li>
                  ))}
                </ul>
                {q.chosen_index == null && <p className="mt-1 text-xs text-muted-foreground">Not answered</p>}
                {q.explanation && (
                  <p className="mt-2 rounded-md bg-muted/60 px-3 py-2 text-sm">
                    <span className="font-medium">Why: </span>
                    {q.explanation}
                  </p>
                )}
                <p className="mt-2 text-xs text-muted-foreground">
                  {[q.topic, q.document_title].filter(Boolean).join(" · ")}
                </p>
              </li>
            ),
          )}
        </ol>
      </section>
    </div>
  );
}
