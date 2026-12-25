"""Insight content shapes. LLM output is validated against these before storage."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.db.models import DocumentInsight, InsightKind

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

EntityType = Literal[
    "person", "organization", "location", "date", "money", "product", "law", "other"
]


class Topic(BaseModel):
    name: Short
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""


class Entity(BaseModel):
    name: Short
    type: EntityType = "other"


class Overview(BaseModel):
    """Generated on ingestion: stored as four insights (summary, topics, entities, questions)."""

    summary: Long
    topics: list[Topic] = Field(default_factory=list, max_length=12)
    entities: list[Entity] = Field(default_factory=list, max_length=40)
    suggested_questions: list[Short] = Field(default_factory=list, max_length=8)


class Flashcard(BaseModel):
    front: Short
    back: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Flashcards(BaseModel):
    cards: list[Flashcard] = Field(min_length=1, max_length=30)


class QuizQuestion(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    options: list[Short] = Field(min_length=2, max_length=6)
    answer_index: int = Field(ge=0)
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""

    @model_validator(mode="after")
    def _answer_in_range(self) -> QuizQuestion:
        if self.answer_index >= len(self.options):
            raise ValueError("answer_index must point at one of the options")
        return self


class Quiz(BaseModel):
    questions: list[QuizQuestion] = Field(min_length=1, max_length=20)


class GlossaryTerm(BaseModel):
    term: Short
    definition: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class Glossary(BaseModel):
    terms: list[GlossaryTerm] = Field(min_length=1, max_length=60)


class MindMapNode(BaseModel):
    title: Short
    children: list[MindMapNode] = Field(default_factory=list, max_length=12)


class MindMap(BaseModel):
    root: MindMapNode

    @model_validator(mode="after")
    def _limit_depth(self) -> MindMap:
        def prune(node: MindMapNode, depth: int) -> None:
            if depth >= 4:
                node.children = []
            for child in node.children:
                prune(child, depth + 1)

        prune(self.root, 1)
        return self


# On-demand kinds and the model each must satisfy.
STUDY_MODELS: dict[InsightKind, type[BaseModel]] = {
    InsightKind.FLASHCARDS: Flashcards,
    InsightKind.QUIZ: Quiz,
    InsightKind.GLOSSARY: Glossary,
    InsightKind.MIND_MAP: MindMap,
}
OVERVIEW_KINDS = (
    InsightKind.SUMMARY,
    InsightKind.TOPICS,
    InsightKind.ENTITIES,
    InsightKind.SUGGESTED_QUESTIONS,
)

StudyKind = Literal["flashcards", "quiz", "glossary", "mind_map"]


class InsightRead(BaseModel):
    """One stored insight."""

    id: uuid.UUID
    document_id: uuid.UUID
    kind: InsightKind
    language: str
    content: dict[str, Any]
    model: str | None
    updated_at: datetime

    @classmethod
    def build(cls, insight: DocumentInsight) -> InsightRead:
        """From the ORM row."""
        return cls(
            id=insight.id,
            document_id=insight.document_id,
            kind=insight.kind,
            language=insight.language,
            content=insight.content,
            model=insight.model,
            updated_at=insight.updated_at,
        )


class InsightList(BaseModel):
    """Insights of a document."""

    items: list[InsightRead]
    generating: bool = Field(
        description="True while the automatic overview is still expected (document just ingested)."
    )
