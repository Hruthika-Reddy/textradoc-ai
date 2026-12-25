"""Hand-off from the API to the ingestion worker."""

from __future__ import annotations

import uuid
from typing import Protocol

import anyio

INGEST_TASK_NAME = "documind.ingest_document"
INGESTION_QUEUE = "ingestion"


class IngestionQueue(Protocol):
    """Schedules a document for background processing."""

    async def enqueue(self, document_id: uuid.UUID) -> None:
        """Queue the document. Raises if the broker is unreachable."""


class CeleryIngestionQueue:
    """Sends the task by name, so the API never imports worker code or ML libraries."""

    async def enqueue(self, document_id: uuid.UUID) -> None:
        """Publish the Celery task (blocking broker I/O runs in a thread)."""
        from app.workers.celery_app import celery_app

        await anyio.to_thread.run_sync(
            lambda: celery_app.send_task(
                INGEST_TASK_NAME, args=[str(document_id)], queue=INGESTION_QUEUE
            )
        )
