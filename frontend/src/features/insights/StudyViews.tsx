import { CheckCircle2Icon, ChevronRightIcon, CopyIcon, RotateCcwIcon, XCircleIcon } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { studyApi } from "@/api/endpoints";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import type { FlashcardReview, InsightContentMap, MindMapNode } from "@/types/api";

import { toOutline } from "./outline";

const cardKey = (front: string) => front.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
type CardFilter = "all" | "learning" | "new";

/** Key points as cards the user marks "I know this" or "Still learning" (saved per user). */
export function Flashcards({
  content,
  workspaceId,
  documentId,
}: {
  content: InsightContentMap["flashcards"];
  workspaceId: string;
  documentId: string;
}) {
  const client = useQueryClient();
  const [filter, setFilter] = useState<CardFilter>("all");
  const reviewsKey = ["flashcard-reviews", workspaceId, documentId] as const;
  const reviews = useQuery({ queryKey: reviewsKey, queryFn: () => studyApi.cardReviews(workspaceId, documentId) });
  const status = useMemo(
    () => new Map((reviews.data ?? []).map((r) => [cardKey(r.front), r.known])),
    [reviews.data],
  );
  const mark = useMutation({
    mutationFn: ({ front, known }: { front: string; known: boolean }) =>
      studyApi.reviewCard(workspaceId, documentId, front, known),
    onMutate: ({ front, known }) => {
      client.setQueryData<FlashcardReview[]>(reviewsKey, (old = []) => [
        ...old.filter((r) => cardKey(r.front) !== cardKey(front)),
        { front, known },
      ]);
    },
    onSuccess: () => void client.invalidateQueries({ queryKey: ["progress", workspaceId] }),
    onError: (error) => {
      toast.error(errorMessage(error));
      void client.invalidateQueries({ queryKey: reviewsKey });
    },
  });

  const known = content.cards.filter((c) => status.get(cardKey(c.front)) === true).length;
  const learning = content.cards.filter((c) => status.get(cardKey(c.front)) === false).length;
  const cards = content.cards
    .map((card, i) => ({ card, i, state: status.get(cardKey(card.front)) }))
    .filter(({ state }) => (filter === "learning" ? state === false : filter === "new" ? state === undefined : true));
  const copy = () => {
    const text = content.cards.map((card) => `- ${card.front}: ${card.back}`).join("\n");
    void navigator.clipboard.writeText(text).then(() => toast.success("Key points copied"));
  };
  const filters: { value: CardFilter; label: string }[] = [
    { value: "all", label: `All (${content.cards.length})` },
    { value: "learning", label: `Still learning (${learning})` },
    { value: "new", label: `Not marked (${content.cards.length - known - learning})` },
  ];

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span>
            <span className="font-medium text-success">{known} known</span> · {learning} still learning
          </span>
          <Button variant="ghost" size="sm" onClick={copy}>
            <CopyIcon /> Copy all
          </Button>
        </div>
        <div
          className="flex h-2 overflow-hidden rounded-full bg-muted"
          role="img"
          aria-label={`${known} of ${content.cards.length} cards known`}
        >
          <div className="bg-success" style={{ width: `${(known / content.cards.length) * 100}%` }} />
          <div className="bg-amber-500" style={{ width: `${(learning / content.cards.length) * 100}%` }} />
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show cards">
        {filters.map((f) => (
          <Button
            key={f.value}
            size="sm"
            variant={filter === f.value ? "secondary" : "ghost"}
            aria-pressed={filter === f.value}
            onClick={() => setFilter(f.value)}
          >
            {f.label}
          </Button>
        ))}
      </div>
      {!cards.length && (
        <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">
          {filter === "learning" ? "Nothing left to learn here. Well done!" : "Every card is marked."}
        </p>
      )}
      <ol className="grid gap-3 sm:grid-cols-2">
        {cards.map(({ card, i, state }) => (
          <li
            key={`${i}-${card.front}`}
            className={cn(
              "flex flex-col gap-3 rounded-xl border border-l-4 bg-card p-4 text-sm",
              state === true ? "border-l-success" : state === false ? "border-l-amber-500" : "border-l-primary",
            )}
          >
            <div className="flex gap-3">
              <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                {i + 1}
              </span>
              <div className="min-w-0 space-y-1">
                <p className="font-semibold">{card.front}</p>
                <p className="text-muted-foreground">{card.back}</p>
              </div>
            </div>
            <div className="mt-auto flex gap-1.5">
              <Button
                size="sm"
                variant={state === true ? "secondary" : "ghost"}
                aria-pressed={state === true}
                className={cn(state === true && "text-success")}
                onClick={() => mark.mutate({ front: card.front, known: true })}
              >
                <CheckCircle2Icon /> I know this
              </Button>
              <Button
                size="sm"
                variant={state === false ? "secondary" : "ghost"}
                aria-pressed={state === false}
                className={cn(state === false && "text-amber-700 dark:text-amber-400")}
                onClick={() => mark.mutate({ front: card.front, known: false })}
              >
                <RotateCcwIcon /> Still learning
              </Button>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function QuizView({ content }: { content: InsightContentMap["quiz"] }) {
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [checked, setChecked] = useState(false);
  const score = content.questions.filter((q, i) => answers[i] === q.answer_index).length;
  const reset = () => {
    setAnswers({});
    setChecked(false);
  };
  return (
    <div className="space-y-5">
      {content.questions.map((q, i) => (
        <fieldset key={`${i}-${q.question}`} className="space-y-2">
          <legend className="mb-1 text-sm font-medium">
            {i + 1}. {q.question}
          </legend>
          {q.options.map((option, j) => {
            const chosen = answers[i] === j;
            const correct = j === q.answer_index;
            return (
              <label
                key={`${j}-${option}`}
                className={cn(
                  "flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm",
                  checked && correct && "border-success bg-success/10",
                  checked && chosen && !correct && "border-destructive bg-destructive/10",
                  !checked && chosen && "border-primary bg-primary/5",
                )}
              >
                <input
                  type="radio"
                  name={`q-${i}`}
                  className="accent-primary"
                  checked={chosen}
                  disabled={checked}
                  onChange={() => setAnswers((a) => ({ ...a, [i]: j }))}
                />
                <span className="flex-1">{option}</span>
                {checked && correct && <CheckCircle2Icon className="size-4 text-success" />}
                {checked && chosen && !correct && <XCircleIcon className="size-4 text-destructive" />}
              </label>
            );
          })}
          {checked && q.explanation && <p className="text-xs text-muted-foreground">{q.explanation}</p>}
        </fieldset>
      ))}
      <div className="flex items-center gap-3">
        {checked ? (
          <>
            <p className="text-sm font-medium" role="status">
              Score: {score} / {content.questions.length}
            </p>
            <Button variant="outline" size="sm" onClick={reset}>
              <RotateCcwIcon /> Try again
            </Button>
          </>
        ) : (
          <Button size="sm" disabled={Object.keys(answers).length === 0} onClick={() => setChecked(true)}>
            Check answers
          </Button>
        )}
      </div>
    </div>
  );
}

export function GlossaryView({ content }: { content: InsightContentMap["glossary"] }) {
  const [filter, setFilter] = useState("");
  const terms = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    return [...content.terms]
      .sort((a, b) => a.term.localeCompare(b.term))
      .filter((t) => !needle || `${t.term} ${t.definition}`.toLowerCase().includes(needle));
  }, [content.terms, filter]);
  return (
    <div className="space-y-3">
      <Input
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        placeholder="Filter terms…"
        aria-label="Filter terms"
        className="max-w-xs"
      />
      <dl className="divide-y">
        {terms.map((t) => (
          <div key={t.term} className="py-2.5">
            <dt className="text-sm font-medium">{t.term}</dt>
            <dd className="text-sm text-muted-foreground">{t.definition}</dd>
          </div>
        ))}
        {terms.length === 0 && <p className="py-4 text-sm text-muted-foreground">No matching terms.</p>}
      </dl>
    </div>
  );
}

function MindMapBranch({ node, depth }: { node: MindMapNode; depth: number }) {
  if (!node.children.length)
    return <li className="py-0.5 pl-5 text-sm text-muted-foreground">{node.title}</li>;
  return (
    <li>
      <details open={depth < 2} className="group">
        <summary className="flex cursor-pointer list-none items-center gap-1 py-0.5 text-sm">
          <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" />
          <span className={cn(depth === 0 ? "font-semibold" : "font-medium")}>{node.title}</span>
        </summary>
        <ul className="ml-2 border-l pl-3">
          {node.children.map((child, i) => (
            <MindMapBranch key={`${i}-${child.title}`} node={child} depth={depth + 1} />
          ))}
        </ul>
      </details>
    </li>
  );
}

export function MindMapView({ content }: { content: InsightContentMap["mind_map"] }) {
  return (
    <div className="space-y-3">
      <Button
        variant="outline"
        size="sm"
        onClick={() =>
          void navigator.clipboard.writeText(toOutline(content.root)).then(() => toast.success("Outline copied."))
        }
      >
        <CopyIcon /> Copy as outline
      </Button>
      <ul>
        <MindMapBranch node={content.root} depth={0} />
      </ul>
    </div>
  );
}
