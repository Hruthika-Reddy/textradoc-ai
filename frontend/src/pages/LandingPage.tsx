import {
  ClipboardCheckIcon,
  FileSearchIcon,
  LanguagesIcon,
  MessageSquareQuoteIcon,
  SparklesIcon,
  UsersIcon,
} from "lucide-react";
import { Link } from "react-router";

import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Button } from "@/components/ui/button";
import { useCurrentUser } from "@/hooks/useAuth";

const FEATURES = [
  {
    icon: MessageSquareQuoteIcon,
    title: "Answers with sources",
    text: "Ask questions in plain language. Every answer cites the document and page, and opens the highlighted passage.",
  },
  {
    icon: FileSearchIcon,
    title: "PDFs, Office files and web pages",
    text: "Upload PDF (scanned pages included), Word, PowerPoint, text and CSV files, or import a web page.",
  },
  {
    icon: ClipboardCheckIcon,
    title: "Practice tests",
    text: "Generate a timed multiple-choice test from any documents, then see your score and weak topics.",
  },
  {
    icon: SparklesIcon,
    title: "Instant insights",
    text: "Summaries, key topics, flashcards, quizzes, a glossary and a mind map for every document.",
  },
  {
    icon: UsersIcon,
    title: "Shared workspaces",
    text: "Organise documents into workspaces, invite people as owners, editors or viewers, and keep chat history.",
  },
  {
    icon: LanguagesIcon,
    title: "Any language",
    text: "Ask in the language you prefer, and the answer comes back in the same one.",
  },
];

export function LandingPage() {
  const { data: user } = useCurrentUser();
  return (
    <div className="min-h-full bg-gradient-to-b from-primary/5 to-background">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
        <Logo />
        <div className="flex items-center gap-2">
          <ThemeToggle />
          {user ? (
            <Button asChild>
              <Link to="/app">Open app</Link>
            </Button>
          ) : (
            <>
              <Button variant="ghost" asChild>
                <Link to="/login">Sign in</Link>
              </Button>
              <Button asChild>
                <Link to="/register">Get started</Link>
              </Button>
            </>
          )}
        </div>
      </header>
      <section className="mx-auto max-w-3xl px-6 pt-16 pb-12 text-center sm:pt-24">
        <h1 className="text-4xl font-bold tracking-tight text-balance sm:text-5xl">
          Ask your documents anything. <span className="text-primary">Get answers you can verify.</span>
        </h1>
        <p className="mt-5 text-lg text-pretty text-muted-foreground">
          Upload PDFs, Office files and web pages. TextraDoc AI finds the relevant passages and answers from them,
          citing the exact page.
        </p>
        <div className="mt-8 flex justify-center gap-3">
          <Button size="lg" asChild>
            <Link to={user ? "/app" : "/register"}>{user ? "Open app" : "Get started free"}</Link>
          </Button>
          {!user && (
            <Button size="lg" variant="outline" asChild>
              <Link to="/login">Sign in</Link>
            </Button>
          )}
        </div>
      </section>
      <section className="mx-auto grid max-w-6xl gap-4 px-6 pb-24 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map(({ icon: Icon, title, text }) => (
          <div key={title} className="rounded-xl border bg-card p-5 shadow-xs">
            <Icon className="size-5 text-primary" />
            <h3 className="mt-3 font-semibold">{title}</h3>
            <p className="mt-1 text-sm text-muted-foreground">{text}</p>
          </div>
        ))}
      </section>
    </div>
  );
}
