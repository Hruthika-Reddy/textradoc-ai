"""Exam preparation and progress: practice tests, flashcard reviews and the overview.

Tests are written by the model from the chosen documents in one call (while the user
waits, like the other study tools). Options are shuffled afterwards, because models tend
to put the right answer first. Answers stay on the server until an attempt is submitted.
Everything here is private to the user: other members of the workspace see nothing.
"""

from __future__ import annotations

import hashlib
import logging
import random
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError, ServiceUnavailableError
from app.db.base import utcnow
from app.db.models import (
    Document,
    DocumentStatus,
    PracticeAttempt,
    PracticeTest,
    User,
    WorkspaceRole,
)
from app.repositories.documents import DocumentRepository
from app.repositories.insights import InsightRepository
from app.repositories.study import StudyRepository
from app.schemas.study import (
    AttemptCreate,
    AttemptPoint,
    AttemptResult,
    DocumentFlashcards,
    FlashcardReviewIn,
    FlashcardReviewRead,
    GeneratedQuestion,
    PracticeTestCreate,
    PracticeTestSummary,
    ProgressOverview,
    TopicProgress,
    percent,
    review,
)
from app.services.access import WorkspaceAccess
from app.services.generation.practice_prompts import practice_messages
from app.services.insights import select_text
from app.services.language import UNDETERMINED
from app.services.llm_providers.base import (
    GenerationOptions,
    LLMError,
    LLMProvider,
    parse_json_object,
)

logger = logging.getLogger(__name__)

MAX_TESTS_LISTED = 50
HISTORY_POINTS = 20
TOPIC_ATTEMPTS = 100  # recent attempts that feed the topic scores
WEAK_BELOW = 0.6
STRONG_FROM = 0.8
STUDY_WINDOW_DAYS = 14


def card_key(front: str) -> str:
    """Stable id for a flashcard: its heading, ignoring case and spacing."""
    return hashlib.sha256(" ".join(front.casefold().split()).encode()).hexdigest()


def shuffle_options(question: GeneratedQuestion, rng: random.Random) -> GeneratedQuestion:
    """Move the right answer to a random position."""
    order = list(range(len(question.options)))
    rng.shuffle(order)
    return question.model_copy(
        update={
            "options": [question.options[i] for i in order],
            "answer_index": order.index(question.answer_index),
        }
    )


def parse_questions(raw: Mapping[str, object], count: int) -> list[GeneratedQuestion]:
    """Valid, distinct questions from the model's JSON (invalid ones are dropped)."""
    items = raw.get("questions")
    questions: list[GeneratedQuestion] = []
    seen: set[str] = set()
    for item in items if isinstance(items, list) else []:
        try:
            question = GeneratedQuestion.model_validate(item)
        except ValidationError:
            continue
        key = " ".join(question.question.casefold().split())
        if key not in seen:
            seen.add(key)
            questions.append(question)
    return questions[:count]


def topic_scores(
    attempts: Sequence[tuple[PracticeAttempt, PracticeTest]],
) -> list[TopicProgress]:
    """Correct/total per topic over the given attempts."""
    totals: dict[str, list[int]] = {}
    names: dict[str, str] = {}
    for attempt, test in attempts:
        for i, q in enumerate(test.questions):
            name = (q.get("topic") or "").strip()
            if not name:
                continue
            key = name.casefold()
            names.setdefault(key, name)
            chosen = attempt.answers[i] if i < len(attempt.answers) else None
            counts = totals.setdefault(key, [0, 0])
            counts[0] += int(chosen == q["answer_index"])
            counts[1] += 1
    return [
        TopicProgress(topic=names[k], correct=c, total=n, percent=percent(c, n))
        for k, (c, n) in totals.items()
    ]


def streak(days: set[date], today: date) -> int:
    """Consecutive study days ending today (or yesterday, if today has nothing yet)."""
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count


class StudyService:
    """Practice tests and progress behind workspace access control."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        llm: LLMProvider,
        *,
        rng: random.Random | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._llm = llm
        self._rng = rng or random.Random()  # noqa: S311 - option order, not security
        self._access = WorkspaceAccess(session)
        self._repo = StudyRepository(session)
        self._documents = DocumentRepository(session)

    # --- practice tests --------------------------------------------------------------
    async def create_test(
        self, workspace_id: uuid.UUID, user: User, request: PracticeTestCreate
    ) -> PracticeTest:
        """Write a test from the chosen documents now (viewers may: it only reads)."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        if not getattr(self._llm, "providers", True):
            raise ServiceUnavailableError("No language model is configured.")
        documents = await self._ready_documents(workspace_id, request.document_ids)

        budget = self._settings.insights_max_input_tokens // len(documents)
        insights = InsightRepository(self._session)
        materials = []
        for document in documents:
            sections = await insights.section_texts(document.id)
            if sections:
                materials.append((document, select_text(sections, budget)))
        if not materials:
            raise BadRequestError("The chosen material has no readable text.")

        count = request.question_count
        options = GenerationOptions(
            temperature=0.4, max_output_tokens=min(400 * count + 300, 8000), json_mode=True
        )
        messages = practice_messages(
            [(d.title, text) for d, text in materials], count, request.difficulty
        )
        try:
            completion = await self._llm.complete(messages, options)
            questions = parse_questions(parse_json_object(completion.text), count)
        except LLMError as exc:
            raise ServiceUnavailableError(
                "The AI is busy right now. Please try again in a moment."
            ) from exc
        except ValueError:
            questions = []
        if len(questions) < max(3, count // 2):
            raise ServiceUnavailableError(
                "The AI could not write a good test this time. Please try again."
            )

        stored = []
        for question in questions:
            shuffled = shuffle_options(question, self._rng)
            document = materials[min(max(question.source, 1), len(materials)) - 1][0]
            stored.append(
                {
                    "question": shuffled.question,
                    "options": shuffled.options,
                    "answer_index": shuffled.answer_index,
                    "explanation": shuffled.explanation,
                    "topic": shuffled.topic,
                    "document_id": str(document.id),
                    "document_title": document.title,
                }
            )
        titles = [d.title for d, _ in materials]
        title = titles[0] if len(titles) == 1 else f"{titles[0]} + {len(titles) - 1} more"
        test = PracticeTest(
            workspace_id=workspace_id,
            user_id=user.id,
            title=f"{title} · {len(stored)} questions"[:300],
            document_ids=[str(d.id) for d, _ in materials],
            difficulty=request.difficulty,
            language=materials[0][0].language or UNDETERMINED,
            time_limit_minutes=request.time_limit_minutes,
            questions=stored,
            model=completion.usage.model,
        )
        self._session.add(test)
        await self._session.commit()
        return test

    async def _ready_documents(
        self, workspace_id: uuid.UUID, document_ids: Sequence[uuid.UUID]
    ) -> list[Document]:
        documents = []
        for document_id in dict.fromkeys(document_ids):
            document = await self._documents.get(workspace_id, document_id)
            if document is None:
                raise NotFoundError("Document not found.")
            if document.status is not DocumentStatus.READY:
                raise BadRequestError(f"“{document.title}” is still being processed.")
            documents.append(document)
        return documents

    async def list_tests(self, workspace_id: uuid.UUID, user: User) -> list[PracticeTestSummary]:
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        tests = await self._repo.list_tests(workspace_id, user.id, limit=MAX_TESTS_LISTED)
        attempts: dict[uuid.UUID, list[int]] = {}
        for attempt in await self._repo.attempts_for_tests([t.id for t in tests]):
            attempts.setdefault(attempt.test_id, []).append(percent(attempt.correct, attempt.total))
        return [
            PracticeTestSummary(
                id=t.id,
                title=t.title,
                question_count=len(t.questions),
                difficulty=t.difficulty,
                time_limit_minutes=t.time_limit_minutes,
                created_at=t.created_at,
                attempts=len(attempts.get(t.id, [])),
                best_percent=max(attempts[t.id]) if t.id in attempts else None,
                last_percent=attempts[t.id][-1] if t.id in attempts else None,
            )
            for t in tests
        ]

    async def get_test(
        self, workspace_id: uuid.UUID, test_id: uuid.UUID, user: User
    ) -> PracticeTest:
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        test = await self._repo.get_test(workspace_id, user.id, test_id)
        if test is None:
            raise NotFoundError("Practice test not found.")
        return test

    async def delete_test(self, workspace_id: uuid.UUID, test_id: uuid.UUID, user: User) -> None:
        test = await self.get_test(workspace_id, test_id, user)
        await self._session.delete(test)
        await self._session.commit()

    async def submit(
        self, workspace_id: uuid.UUID, test_id: uuid.UUID, user: User, body: AttemptCreate
    ) -> AttemptResult:
        """Mark the answers and keep the attempt."""
        test = await self.get_test(workspace_id, test_id, user)
        total = len(test.questions)
        if len(body.answers) > total:
            raise BadRequestError("More answers than questions.")
        answers: list[int | None] = [
            a if a is not None and 0 <= a < len(test.questions[i]["options"]) else None
            for i, a in enumerate(body.answers)
        ]
        answers += [None] * (total - len(answers))
        correct = sum(a == q["answer_index"] for a, q in zip(answers, test.questions, strict=True))
        attempt = PracticeAttempt(
            test_id=test.id,
            workspace_id=workspace_id,
            user_id=user.id,
            answers=answers,
            correct=correct,
            total=total,
            duration_seconds=body.duration_seconds,
        )
        self._session.add(attempt)
        await self._session.commit()
        return review(test, attempt)

    async def get_attempt(
        self, workspace_id: uuid.UUID, test_id: uuid.UUID, attempt_id: uuid.UUID, user: User
    ) -> AttemptResult:
        test = await self.get_test(workspace_id, test_id, user)
        attempt = await self._repo.get_attempt(test.id, user.id, attempt_id)
        if attempt is None:
            raise NotFoundError("Attempt not found.")
        return review(test, attempt)

    # --- flashcards ------------------------------------------------------------------
    async def review_card(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User, body: FlashcardReviewIn
    ) -> None:
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        if await self._documents.get(workspace_id, document_id) is None:
            raise NotFoundError("Document not found.")
        await self._repo.upsert_review(
            workspace_id=workspace_id,
            user_id=user.id,
            document_id=document_id,
            card_key=card_key(body.front),
            front=body.front,
            known=body.known,
        )
        await self._session.commit()

    async def card_reviews(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User
    ) -> list[FlashcardReviewRead]:
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        reviews = await self._repo.reviews_for_document(user.id, document_id)
        return [FlashcardReviewRead(front=r.front, known=r.known) for r in reviews]

    # --- overview --------------------------------------------------------------------
    async def overview(self, workspace_id: uuid.UUID, user: User) -> ProgressOverview:
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        recent = await self._repo.recent_attempts(workspace_id, user.id, limit=TOPIC_ATTEMPTS)
        scores = [percent(a.correct, a.total) for a, _ in recent]
        topics = topic_scores(recent)
        weak = sorted(
            (t for t in topics if t.correct / t.total < WEAK_BELOW),
            key=lambda t: (t.percent, -t.total),
        )
        strong = sorted(
            (t for t in topics if t.correct / t.total >= STRONG_FROM),
            key=lambda t: (-t.percent, -t.total),
        )
        cards = await self._repo.flashcard_counts(workspace_id, user.id)

        today = utcnow().date()
        since = utcnow() - timedelta(days=STUDY_WINDOW_DAYS)
        days = {t.date() for t in await self._repo.activity_times(workspace_id, user.id, since)}
        return ProgressOverview(
            tests_taken=len(recent),
            average_percent=round(sum(scores) / len(scores)) if scores else None,
            best_percent=max(scores) if scores else None,
            questions_answered=sum(a.total for a, _ in recent),
            history=[
                AttemptPoint(
                    attempt_id=a.id,
                    test_id=t.id,
                    title=t.title,
                    percent=percent(a.correct, a.total),
                    created_at=a.created_at,
                )
                for a, t in reversed(recent[:HISTORY_POINTS])
            ],
            weak_topics=weak[:8],
            strong_topics=strong[:8],
            flashcards_known=sum(k for _, _, k, _ in cards),
            flashcards_learning=sum(lr for _, _, _, lr in cards),
            flashcards=[
                DocumentFlashcards(document_id=d, title=t, known=k, learning=lr)
                for d, t, k, lr in cards
            ],
            study_days=sorted(d.isoformat() for d in days),
            streak_days=streak(days, today),
        )
