"""Celery tasks."""

from __future__ import annotations

import asyncio
import logging
import uuid

from celery import Task
from celery.exceptions import SoftTimeLimitExceeded

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.queue import INGEST_TASK_NAME, INGESTION_QUEUE
from app.services.insights import InsightGenerationError, InsightGenerator
from app.services.jobs import INSIGHTS_TASK_NAME
from app.services.llm_providers.base import LLMError
from app.workers.celery_app import celery_app
from app.workers.runtime import ingestion_pipeline, llm_runtime

logger = logging.getLogger(__name__)

GENERIC_FAILURE = "Processing failed after several attempts. Try reprocessing the document."
TIMEOUT_FAILURE = "Processing took too long. Try splitting the document into smaller files."


async def _run(document_id: uuid.UUID) -> None:
    async with ingestion_pipeline(get_settings()) as pipeline:
        await pipeline.run(document_id)


async def _mark_failed(document_id: uuid.UUID, message: str) -> None:
    async with ingestion_pipeline(get_settings()) as pipeline:
        await pipeline.mark_failed(document_id, message)


async def _mark_retrying(document_id: uuid.UUID, attempt: int, max_attempts: int) -> None:
    async with ingestion_pipeline(get_settings()) as pipeline:
        await pipeline.mark_retrying(document_id, attempt, max_attempts)


@celery_app.task(name=INGEST_TASK_NAME, bind=True, max_retries=None)
def ingest_document(self: Task[[str], None], document_id: str) -> None:
    """Ingest one document; retry transient failures with exponential backoff."""
    doc_id = uuid.UUID(document_id)
    max_retries = get_settings().ingestion_max_retries
    try:
        asyncio.run(_run(doc_id))
    except IngestionError as exc:  # permanent: tell the user why, do not retry
        logger.info("ingestion rejected", extra={"document_id": document_id, "reason": str(exc)})
        asyncio.run(_mark_failed(doc_id, str(exc)))
    except SoftTimeLimitExceeded:
        logger.error("ingestion timed out", extra={"document_id": document_id})
        asyncio.run(_mark_failed(doc_id, TIMEOUT_FAILURE))
    except Exception as exc:
        attempt = self.request.retries + 1
        if attempt > max_retries:
            logger.exception("ingestion failed permanently", extra={"document_id": document_id})
            asyncio.run(_mark_failed(doc_id, GENERIC_FAILURE))
            return
        logger.warning(
            "ingestion failed; will retry",
            extra={"document_id": document_id, "attempt": attempt},
            exc_info=True,
        )
        asyncio.run(_mark_retrying(doc_id, attempt, max_retries))
        raise self.retry(exc=exc, countdown=min(300, 10 * 2 ** (attempt - 1))) from exc
    else:
        _queue_insights(document_id)


def _queue_insights(document_id: str) -> None:
    """Ask for the automatic overview; a broker hiccup must not fail ingestion."""
    if not get_settings().insights_auto_generate:
        return
    try:
        celery_app.send_task(INSIGHTS_TASK_NAME, args=[document_id], queue=INGESTION_QUEUE)
    except Exception:
        logger.warning("could not queue insights", extra={"document_id": document_id})


async def _overview(document_id: uuid.UUID) -> None:
    settings = get_settings()
    async with llm_runtime(settings) as (database, llm):
        if not llm.providers:
            logger.info("no LLM configured; skipping document insights")
            return
        generator = InsightGenerator(
            database, llm, max_input_tokens=settings.insights_max_input_tokens
        )
        await generator.generate_overview(document_id)


@celery_app.task(name=INSIGHTS_TASK_NAME, bind=True, max_retries=2)
def generate_insights(self: Task[[str], None], document_id: str) -> None:
    """Summary, topics, entities and suggested questions after ingestion (best effort)."""
    try:
        asyncio.run(_overview(uuid.UUID(document_id)))
    except (AppError, InsightGenerationError) as exc:
        logger.info("insights skipped", extra={"document_id": document_id, "reason": str(exc)})
    except LLMError as exc:
        if self.request.retries >= 2:
            logger.warning("insights failed", extra={"document_id": document_id})
            return
        raise self.retry(exc=exc, countdown=30 * 2**self.request.retries) from exc
