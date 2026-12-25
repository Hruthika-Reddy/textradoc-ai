"""Practice tests, attempts and study progress."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.db.models import PracticeAttempt, PracticeTest

Difficulty = Literal["easy", "medium", "hard", "mixed"]
QUESTION_COUNTS = (5, 10, 15, 20)


class PracticeTestCreate(BaseModel):
    """Which chapters to test, how many questions, and how hard."""

    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=5)
    question_count: Literal[5, 10, 15, 20] = 10
    difficulty: Difficulty = "mixed"
    time_limit_minutes: int | None = Field(default=None, ge=1, le=120)


class GeneratedQuestion(BaseModel):
    """One question as the model writes it (validated before it is stored)."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=600)]
    options: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    ] = Field(min_length=4, max_length=4)
    answer_index: int = Field(ge=0, le=3)
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    source: int = 1

    @model_validator(mode="after")
    def _distinct_options(self) -> GeneratedQuestion:
        if len({o.casefold() for o in self.options}) != len(self.options):
            raise ValueError("options must differ")
        return self


class QuestionRead(BaseModel):
    """A question while the test is being taken: no answer, no explanation."""

    question: str
    options: list[str]
    topic: str
    document_title: str


class PracticeTestRead(BaseModel):
    """A test to take."""

    id: uuid.UUID
    title: str
    document_ids: list[uuid.UUID]
    difficulty: str
    language: str
    time_limit_minutes: int | None
    questions: list[QuestionRead]
    created_at: datetime

    @classmethod
    def build(cls, test: PracticeTest) -> PracticeTestRead:
        return cls(
            id=test.id,
            title=test.title,
            document_ids=[uuid.UUID(d) for d in test.document_ids],
            difficulty=test.difficulty,
            language=test.language,
            time_limit_minutes=test.time_limit_minutes,
            questions=[
                QuestionRead(
                    question=q["question"],
                    options=q["options"],
                    topic=q.get("topic", ""),
                    document_title=q.get("document_title", ""),
                )
                for q in test.questions
            ],
            created_at=test.created_at,
        )


class PracticeTestSummary(BaseModel):
    """A test in the list, with how the user has done on it."""

    id: uuid.UUID
    title: str
    question_count: int
    difficulty: str
    time_limit_minutes: int | None
    created_at: datetime
    attempts: int
    best_percent: int | None
    last_percent: int | None


class AttemptCreate(BaseModel):
    """The chosen option per question (None = skipped)."""

    answers: list[int | None] = Field(max_length=20)
    duration_seconds: int | None = Field(default=None, ge=0, le=24 * 3600)


class ReviewedQuestion(BaseModel):
    """A question after submitting: the right answer and why."""

    question: str
    options: list[str]
    answer_index: int
    chosen_index: int | None
    is_correct: bool
    explanation: str
    topic: str
    document_title: str


class TopicScore(BaseModel):
    topic: str
    correct: int
    total: int

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


class AttemptResult(BaseModel):
    """A submitted attempt, fully marked."""

    id: uuid.UUID
    test_id: uuid.UUID
    title: str
    correct: int
    total: int
    percent: int
    duration_seconds: int | None
    created_at: datetime
    questions: list[ReviewedQuestion]
    topics: list[TopicScore]


def percent(correct: int, total: int) -> int:
    return round(100 * correct / total) if total else 0


def review(test: PracticeTest, attempt: PracticeAttempt) -> AttemptResult:
    """Mark an attempt against the stored answers."""
    reviewed: list[ReviewedQuestion] = []
    topics: dict[str, list[int]] = {}
    for i, q in enumerate(test.questions):
        chosen = attempt.answers[i] if i < len(attempt.answers) else None
        ok = chosen == q["answer_index"]
        reviewed.append(
            ReviewedQuestion(
                question=q["question"],
                options=q["options"],
                answer_index=q["answer_index"],
                chosen_index=chosen,
                is_correct=ok,
                explanation=q.get("explanation", ""),
                topic=q.get("topic", ""),
                document_title=q.get("document_title", ""),
            )
        )
        name = q.get("topic") or "General"
        counts = topics.setdefault(name, [0, 0])
        counts[0] += int(ok)
        counts[1] += 1
    return AttemptResult(
        id=attempt.id,
        test_id=test.id,
        title=test.title,
        correct=attempt.correct,
        total=attempt.total,
        percent=percent(attempt.correct, attempt.total),
        duration_seconds=attempt.duration_seconds,
        created_at=attempt.created_at,
        questions=reviewed,
        topics=[TopicScore(topic=t, correct=c, total=n) for t, (c, n) in topics.items()],
    )


class FlashcardReviewIn(BaseModel):
    """Mark one card as known or still learning."""

    front: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    known: bool


class FlashcardReviewRead(BaseModel):
    front: str
    known: bool


class AttemptPoint(BaseModel):
    """One attempt on the score history chart."""

    attempt_id: uuid.UUID
    test_id: uuid.UUID
    title: str
    percent: int
    created_at: datetime


class TopicProgress(BaseModel):
    topic: str
    correct: int
    total: int
    percent: int


class DocumentFlashcards(BaseModel):
    document_id: uuid.UUID
    title: str
    known: int
    learning: int


class ProgressOverview(BaseModel):
    """Everything the progress page shows, for one user in one workspace."""

    tests_taken: int
    average_percent: int | None
    best_percent: int | None
    questions_answered: int
    history: list[AttemptPoint]
    weak_topics: list[TopicProgress]
    strong_topics: list[TopicProgress]
    flashcards_known: int
    flashcards_learning: int
    flashcards: list[DocumentFlashcards]
    study_days: list[str] = Field(description="ISO dates with activity in the last 14 days.")
    streak_days: int
