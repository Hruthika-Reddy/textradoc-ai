"""Hand-off of background jobs (document insights) to the Celery worker.

Tasks are sent by name so the API never imports worker code.
"""

from __future__ import annotations

import anyio

from app.services.ingestion.queue import INGESTION_QUEUE

INSIGHTS_TASK_NAME = "documind.generate_insights"


async def _send(task_name: str, *args: str) -> None:
    from app.workers.celery_app import celery_app

    await anyio.to_thread.run_sync(
        lambda: celery_app.send_task(task_name, args=list(args), queue=INGESTION_QUEUE)
    )
