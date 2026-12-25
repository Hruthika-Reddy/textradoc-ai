import { useQuery } from "@tanstack/react-query";
import {
  ClipboardCheckIcon,
  FlameIcon,
  GraduationCapIcon,
  LayersIcon,
  TargetIcon,
  TrendingUpIcon,
  TrophyIcon,
  type LucideIcon,
} from "lucide-react";
import { Link } from "react-router";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { errorMessage } from "@/api/client";
import { studyApi } from "@/api/endpoints";
import { ChartFrame } from "@/components/charts/ChartFrame";
import { ChartTooltip } from "@/components/charts/ChartTooltip";
import { AXIS, GRID, seriesColor } from "@/components/charts/theme";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentWorkspace } from "@/hooks/useWorkspace";
import { cn } from "@/lib/utils";
import type { ProgressOverview, TopicProgress } from "@/types/api";

import { progressKey, scoreTone } from "../practice/shared";
import { STUDY_WINDOW, studyStrip } from "./strip";

function StatTile({ icon: Icon, label, value, hint }: { icon: LucideIcon; label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardContent className="flex items-center gap-3 py-4">
        <div className="rounded-lg bg-primary/10 p-2 text-primary">
          <Icon className="size-5" />
        </div>
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">{label}</p>
          <p className="text-2xl font-semibold tabular-nums">{value}</p>
          {hint && <p className="truncate text-xs text-muted-foreground">{hint}</p>}
        </div>
      </CardContent>
    </Card>
  );
}

function TopicRow({ topic, workspaceId, weak }: { topic: TopicProgress; workspaceId: string; weak: boolean }) {
  const q = encodeURIComponent(`Explain ${topic.topic} step by step in simple words, with an example.`);
  return (
    <li className="space-y-1.5">
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="min-w-0 truncate font-medium">{topic.topic}</span>
        <span className={cn("shrink-0 tabular-nums", scoreTone(topic.percent))}>
          {topic.percent}% <span className="text-xs text-muted-foreground">({topic.correct}/{topic.total})</span>
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div
          className={cn("h-full rounded-full", weak ? "bg-destructive/70" : "bg-success")}
          style={{ width: `${Math.max(topic.percent, 3)}%` }}
        />
      </div>
      {weak && (
        <Button size="sm" variant="ghost" className="-ml-2 h-7" asChild>
          <Link to={`/w/${workspaceId}/chat?new=1&q=${q}`}>
            <GraduationCapIcon /> Ask the AI
          </Link>
        </Button>
      )}
    </li>
  );
}

function ScoreHistory({ data }: { data: ProgressOverview["history"] }) {
  const points = data.map((p, i) => ({
    n: `Test ${i + 1}`,
    title: p.title,
    date: new Date(p.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" }),
    Score: p.percent,
  }));
  return (
    <ChartFrame
      title="Score history"
      description="Your last tests, oldest on the left. The dashed line is the 60% pass mark."
      table={{ columns: ["Test", "Date", "Score"], rows: points.map((p) => [p.title, p.date, `${p.Score}%`]) }}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: -16 }}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="n" {...AXIS} interval="preserveStartEnd" />
          <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} {...AXIS} tickFormatter={(v: number) => `${v}%`} />
          <ReferenceLine y={60} stroke="var(--muted-foreground)" strokeDasharray="4 4" />
          <Tooltip
            cursor={{ stroke: "var(--border)" }}
            content={({ active, payload, label }) => {
              const point = payload?.[0]?.payload as (typeof points)[number] | undefined;
              return (
                <ChartTooltip
                  active={active}
                  payload={payload}
                  label={label}
                  format={(v) => `${v}%`}
                  labelFormat={(l) => (point ? `${l} · ${point.date} · ${point.title}` : l)}
                />
              );
            }}
          />
          <Line
            type="monotone"
            dataKey="Score"
            stroke={seriesColor(0)}
            strokeWidth={2}
            dot={{ r: 4, strokeWidth: 2, fill: "var(--card)" }}
            activeDot={{ r: 6 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </ChartFrame>
  );
}

export default function ProgressPage() {
  const { workspaceId, workspace } = useCurrentWorkspace();
  const progress = useQuery({ queryKey: progressKey(workspaceId), queryFn: () => studyApi.progress(workspaceId) });

  if (progress.isLoading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4 p-6">
        <Skeleton className="h-9 w-64" />
        <div className="grid gap-3 sm:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (progress.isError || !progress.data) {
    return <p className="p-6 text-sm text-destructive">{errorMessage(progress.error)}</p>;
  }
  const p = progress.data;
  const started = p.tests_taken > 0 || p.flashcards_known + p.flashcards_learning > 0;
  if (!started) {
    return (
      <EmptyState
        icon={TrendingUpIcon}
        title="Your progress starts here"
        description="Take a practice test or mark flashcards as known. Your scores, weak topics and activity streak will show up on this page."
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Button asChild>
              <Link to={`/w/${workspaceId}/practice`}>
                <ClipboardCheckIcon /> Take a practice test
              </Link>
            </Button>
            <Button variant="outline" asChild>
              <Link to={`/w/${workspaceId}/insights/flashcards`}>
                <LayersIcon /> Open flashcards
              </Link>
            </Button>
          </div>
        }
      />
    );
  }

  const strip = studyStrip(p.study_days);
  const cardsTotal = p.flashcards_known + p.flashcards_learning;

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">My progress</h1>
          <p className="text-sm text-muted-foreground">
            How you are doing in {workspace?.name ?? "this workspace"}. Only you can see this page.
          </p>
        </div>
        <Button asChild>
          <Link to={`/w/${workspaceId}/practice`}>
            <ClipboardCheckIcon /> New practice test
          </Link>
        </Button>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile icon={ClipboardCheckIcon} label="Tests taken" value={String(p.tests_taken)} hint={`${p.questions_answered} questions answered`} />
        <StatTile icon={TargetIcon} label="Average score" value={p.average_percent != null ? `${p.average_percent}%` : "–"} />
        <StatTile icon={TrophyIcon} label="Best score" value={p.best_percent != null ? `${p.best_percent}%` : "–"} />
        <StatTile
          icon={FlameIcon}
          label="Activity streak"
          value={`${p.streak_days} day${p.streak_days === 1 ? "" : "s"}`}
          hint={p.streak_days ? "Keep it going!" : "Use the app today to start one"}
        />
      </div>

      {p.history.length > 0 && <ScoreHistory data={p.history} />}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Topics to work on</CardTitle>
            <CardDescription>Below 60% across your tests. Weakest first.</CardDescription>
          </CardHeader>
          <CardContent>
            {p.weak_topics.length ? (
              <ul className="space-y-4">
                {p.weak_topics.map((t) => (
                  <TopicRow key={t.topic} topic={t} workspaceId={workspaceId} weak />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">
                {p.tests_taken ? "No weak topics right now. Great job!" : "Take a test to find your weak topics."}
              </p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Strong topics</CardTitle>
            <CardDescription>80% or more across your tests.</CardDescription>
          </CardHeader>
          <CardContent>
            {p.strong_topics.length ? (
              <ul className="space-y-4">
                {p.strong_topics.map((t) => (
                  <TopicRow key={t.topic} topic={t} workspaceId={workspaceId} weak={false} />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">Keep practising: topics you master show up here.</p>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Flashcards</CardTitle>
            <CardDescription>
              {cardsTotal
                ? `${p.flashcards_known} known · ${p.flashcards_learning} still learning`
                : "Mark cards in Insights → Flashcards as known or still learning."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {p.flashcards.length ? (
              <ul className="space-y-3">
                {p.flashcards.map((d) => {
                  const total = d.known + d.learning;
                  return (
                    <li key={d.document_id} className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2 text-sm">
                        <Link
                          to={`/w/${workspaceId}/insights/flashcards?doc=${d.document_id}`}
                          className="min-w-0 truncate font-medium hover:underline"
                        >
                          {d.title}
                        </Link>
                        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                          {d.known} known · {d.learning} learning
                        </span>
                      </div>
                      <div className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-muted" aria-hidden>
                        <div className="bg-success" style={{ width: `${(d.known / total) * 100}%` }} />
                        <div className="bg-amber-500" style={{ width: `${(d.learning / total) * 100}%` }} />
                      </div>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <Button variant="outline" size="sm" asChild>
                <Link to={`/w/${workspaceId}/insights/flashcards`}>
                  <LayersIcon /> Open flashcards
                </Link>
              </Button>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Last 14 days</CardTitle>
            <CardDescription>
              Active on {strip.filter((d) => d.active).length} of {STUDY_WINDOW} days (questions, tests or flashcards).
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="grid grid-cols-7 gap-1.5">
              {strip.map((d) => (
                <li
                  key={d.date}
                  title={`${d.label}: ${d.active ? "studied" : "no study"}`}
                  aria-label={`${d.label}: ${d.active ? "studied" : "no study"}`}
                  className={cn(
                    "flex aspect-square items-center justify-center rounded-md border text-xs tabular-nums",
                    d.active ? "border-primary bg-primary text-primary-foreground" : "text-muted-foreground",
                  )}
                >
                  {Number(d.date.slice(8))}
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
