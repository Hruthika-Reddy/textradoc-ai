import {
  BookOpenCheckIcon,
  FileTextIcon,
  LayersIcon,
  ListChecksIcon,
  NetworkIcon,
  type LucideIcon,
} from "lucide-react";

import type { StudyKind } from "@/types/api";

export interface StudySection {
  slug: string;
  label: string;
  icon: LucideIcon;
  /** The study insight this page shows; null for the overview. */
  kind: StudyKind | null;
  description: string;
  hint: string;
}

/** Insights, each on its own page (/insights/<slug>). */
export const STUDY_SECTIONS: StudySection[] = [
  {
    slug: "overview",
    label: "Overview",
    icon: FileTextIcon,
    kind: null,
    description: "A summary of the document, its key topics, important names and questions to ask.",
    hint: "",
  },
  {
    slug: "flashcards",
    label: "Flashcards",
    icon: LayersIcon,
    kind: "flashcards",
    description: "Key points as cards. Mark each one “I know this” or “Still learning”.",
    hint: "The key points of the document as quick recap cards.",
  },
  {
    slug: "quizzes",
    label: "Quizzes",
    icon: ListChecksIcon,
    kind: "quiz",
    description: "A quick multiple-choice quiz to check yourself, with answers explained.",
    hint: "Multiple-choice questions with answers.",
  },
  {
    slug: "glossary",
    label: "Glossary",
    icon: BookOpenCheckIcon,
    kind: "glossary",
    description: "The important terms in the document and what they mean.",
    hint: "Key terms and their definitions.",
  },
  {
    slug: "mind-map",
    label: "Mind map",
    icon: NetworkIcon,
    kind: "mind_map",
    description: "The document's structure as a tree, to see how ideas connect.",
    hint: "The document's structure as a tree.",
  },
];

export function findSection(slug: string | undefined): StudySection | undefined {
  return STUDY_SECTIONS.find((s) => s.slug === slug);
}
