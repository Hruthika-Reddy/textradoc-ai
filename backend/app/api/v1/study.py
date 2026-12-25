"""Exam preparation and progress: practice tests, flashcard reviews, the overview."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, StudyServiceDep, rate_limit
from app.schemas.common import error_responses
from app.schemas.study import (
    AttemptCreate,
    AttemptResult,
    FlashcardReviewIn,
    FlashcardReviewRead,
    PracticeTestCreate,
    PracticeTestRead,
    PracticeTestSummary,
    ProgressOverview,
)

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["study"])


@router.post(
    "/practice-tests",
    dependencies=[Depends(rate_limit("generate"))],
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 404, 422, 503),
    summary="Write a practice test from some documents",
)
async def create_practice_test(
    workspace_id: uuid.UUID, body: PracticeTestCreate, user: CurrentUser, service: StudyServiceDep
) -> PracticeTestRead:
    return PracticeTestRead.build(await service.create_test(workspace_id, user, body))


@router.get("/practice-tests", responses=error_responses(401, 404), summary="Your tests")
async def list_practice_tests(
    workspace_id: uuid.UUID, user: CurrentUser, service: StudyServiceDep
) -> list[PracticeTestSummary]:
    return await service.list_tests(workspace_id, user)


@router.get(
    "/practice-tests/{test_id}",
    responses=error_responses(401, 404),
    summary="A test to take (without the answers)",
)
async def get_practice_test(
    workspace_id: uuid.UUID, test_id: uuid.UUID, user: CurrentUser, service: StudyServiceDep
) -> PracticeTestRead:
    return PracticeTestRead.build(await service.get_test(workspace_id, test_id, user))


@router.delete(
    "/practice-tests/{test_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 404),
    summary="Delete a test and its attempts",
)
async def delete_practice_test(
    workspace_id: uuid.UUID, test_id: uuid.UUID, user: CurrentUser, service: StudyServiceDep
) -> None:
    await service.delete_test(workspace_id, test_id, user)


@router.post(
    "/practice-tests/{test_id}/attempts",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 404, 422),
    summary="Submit answers and get them marked",
)
async def submit_attempt(
    workspace_id: uuid.UUID,
    test_id: uuid.UUID,
    body: AttemptCreate,
    user: CurrentUser,
    service: StudyServiceDep,
) -> AttemptResult:
    return await service.submit(workspace_id, test_id, user, body)


@router.get(
    "/practice-tests/{test_id}/attempts/{attempt_id}",
    responses=error_responses(401, 404),
    summary="A marked attempt",
)
async def get_attempt(
    workspace_id: uuid.UUID,
    test_id: uuid.UUID,
    attempt_id: uuid.UUID,
    user: CurrentUser,
    service: StudyServiceDep,
) -> AttemptResult:
    return await service.get_attempt(workspace_id, test_id, attempt_id, user)


@router.get(
    "/documents/{document_id}/flashcard-reviews",
    responses=error_responses(401, 404),
    summary="Which flashcards you know",
)
async def list_flashcard_reviews(
    workspace_id: uuid.UUID, document_id: uuid.UUID, user: CurrentUser, service: StudyServiceDep
) -> list[FlashcardReviewRead]:
    return await service.card_reviews(workspace_id, document_id, user)


@router.put(
    "/documents/{document_id}/flashcard-reviews",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 404, 422),
    summary="Mark a flashcard as known or still learning",
)
async def review_flashcard(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    body: FlashcardReviewIn,
    user: CurrentUser,
    service: StudyServiceDep,
) -> None:
    await service.review_card(workspace_id, document_id, user, body)


@router.get("/progress", responses=error_responses(401, 404), summary="Your study progress")
async def progress(
    workspace_id: uuid.UUID, user: CurrentUser, service: StudyServiceDep
) -> ProgressOverview:
    return await service.overview(workspace_id, user)
